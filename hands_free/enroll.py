"""Register only in the target user's home, with launch deferred until login."""
import os
from pathlib import Path
import plistlib
import pwd
import subprocess

LABEL = 'local.ziggy.hands-free'


def launch_agent(root, label=LABEL):
    python = root / 'vlm/.venv/bin/python'
    return {
        'Label': label,
        'ProgramArguments': [str(python), '-B', '-s', str(root / 'hands_free/start.py')],
        'WorkingDirectory': str(root),
        'RunAtLoad': True, 'KeepAlive': True, 'ThrottleInterval': 20, 'ExitTimeOut': 50,
        'LimitLoadToSessionType': 'Aqua',
        'EnvironmentVariables': {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin'},
        'Umask': 0o077,
    }


def register(root, home):
    if root.resolve() != home / 'Library/Application Support/Ziggy':
        raise ValueError('Unexpected installation directory')
    agents = home / 'Library/LaunchAgents'
    agents.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.joinpath('vlm/data').mkdir(mode=0o700, exist_ok=True)
    root.joinpath('installed').touch(mode=0o600, exist_ok=False)
    target = agents / (LABEL + '.plist')
    with target.open('xb') as f:
        plistlib.dump(launch_agent(root), f)
    target.chmod(0o600)


if __name__ == '__main__':
    os.umask(0o077)
    uid = os.getuid()
    if uid < 501 or 'admin' in subprocess.check_output(['/usr/bin/id', '-Gn'], text=True).split():
        raise SystemExit('Register from a standard local account only.')
    register(Path(__file__).resolve().parents[1], Path(pwd.getpwuid(uid).pw_dir))
