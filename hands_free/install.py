"""Build from this private checkout. Transfer only after an explicit, in-person installation."""
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

REPO = Path(__file__).resolve().parents[1]
BUILD = Path.home() / 'Library/Application Support/Ziggy Installer'
FILES = ('start.py', 'companion_service.py', 'worker.js', 'panel.html', 'panel.js', 'enroll.py',
         'guide.html', 'checklist.js')
SITE = Path('lib/python3.12/site-packages')


def copy(src, dest, tree=False):
    dest.parent.mkdir(parents=True, exist_ok=True)
    # APFS clones keep the prepared kit local without allocating another full model.
    subprocess.run(['/bin/cp', '-cR' if tree else '-c', str(src), str(dest)], check=True)


def snapshot(src, dest):
    if not (src / 'config.json').is_file():
        raise FileNotFoundError('Required offline snapshot missing: ' + src.name)
    for f in src.iterdir():
        if f.suffix in ('.json', '.safetensors', '.jinja', '.txt', '.model', '.tiktoken', '.npz'):
            copy(f.resolve(strict=True), dest / f.name)


def build(out):
    vlm = REPO / 'vlm'
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for filename in FILES:
        copy(REPO / 'hands_free' / filename, out / 'hands_free' / filename)
    app = out / 'vlm'
    app.mkdir()
    for f in vlm.iterdir():
        if f.is_file() and not f.is_symlink() and (f.suffix in {'.py', '.js', '.swift'} or
                f.name in {'models.json','asr-model.json','dataset_examples.json','index.html','physical-policy.txt'}):
            copy(f, app / f.name)
    copy(vlm / '.runtime/python', app / '.runtime/python', True)
    copy(vlm / '.venv' / SITE, app / '.venv' / SITE, True)
    extra = REPO / 'experiments/reachy-bringup/.venv' / SITE
    for package in ('playwright', 'greenlet'):
        for f in [extra / package, *extra.glob(package+'-*.dist-info')]:
            copy(f, app / '.venv' / SITE / f.name, True)
    for cache in list(app.rglob('__pycache__')):
        shutil.rmtree(cache)
    # No entry points tied to a developer's home directory.
    bin_dir = app / '.venv/bin'
    bin_dir.mkdir()
    for name in ('python', 'python3', 'python3.12'):
        (bin_dir / name).symlink_to('../../.runtime/python/bin/python3.12')
    (app / '.venv/pyvenv.cfg').write_text('include-system-site-packages = false\nversion = 3.12\n')
    # Use the installed Gemma snapshot. Never bundle a Hub token or the rest of the cache.
    spec = json.loads((vlm / 'models.json').read_text())
    snap = spec['gemma12']['local_path']
    spec['gemma12']['local_path'] = 'models/gemma12'
    (app / 'models.json').write_text(json.dumps(spec, indent=2))
    snapshot(vlm / snap, app / 'models/gemma12')
    whisper = json.loads((vlm / 'asr-model.json').read_text())
    rel = Path('models/huggingface/hub') / ('models--'+whisper['repo'].replace('/','--')) / 'snapshots' / whisper['revision']
    snapshot(vlm / rel, app / rel)
    if not list((app / 'models/gemma12').glob('*.safetensors')) or not list((app / rel).glob('weights.*')):
        raise ValueError('Incomplete vision or speech model.')
    for f in out.rglob('*'):
        if f.is_symlink() and (os.readlink(f).startswith('/') or not f.resolve(strict=True).is_relative_to(out.resolve())):
            raise ValueError('External link in kit: ' + str(f.relative_to(out)))
    assert not (app / 'data').exists()


def prepare():
    BUILD.mkdir(mode=0o700, parents=True, exist_ok=True)
    BUILD.chmod(0o700)
    with tempfile.TemporaryDirectory(dir=BUILD) as d:
        new = Path(d) / 'bundle'
        build(new)
        kit = BUILD / 'bundle'
        if kit.exists():
            kit.rename(Path(d) / 'old')
        new.rename(kit)
    print('Offline kit ready. No service has been activated.')


def standard_account(name):
    if not re.fullmatch(r'[a-z][a-z0-9_-]{0,30}', name):
        raise ValueError('Enter the short local account name, for example ziggy.')
    try:
        user = pwd.getpwnam(name)
    except KeyError:
        raise ValueError('Create the standard account first in Users & Groups.') from None
    groups = subprocess.check_output(['/usr/bin/id', '-Gn', name], text=True).split()
    if (user.pw_uid < 501 or user.pw_uid == os.getuid() or 'admin' in groups or
            user.pw_dir != '/Users/' + name or user.pw_name != name):
        raise ValueError('Choose a different, standard local user with its own home folder.')
    return user


def settings(data, include_profile, include_cloud):
    """Only send explicitly selected settings, in memory. No observations or recordings."""
    files = {}
    if include_profile:
        profile = json.loads((data / 'care-profile.json').read_text())
        prefs = json.loads((data / 'companion.json').read_text())
        files['care-profile.json'] = {'profile': profile['profile'], 'deliveries': {}}
        files['companion.json'] = {'preferences': prefs['preferences'], 'notes': {}}
    if include_cloud:
        cfg = json.loads((data / 'gemini-config.json').read_text())
        # Keep the usage counter so installation cannot reset today's limit.
        files['gemini-config.json'] = {k: cfg.get(k) for k in ('enabled','api_key','paid_usage_authorized')}
        if (data / 'gemini-usage.json').exists():
            files['gemini-usage.json'] = json.loads((data / 'gemini-usage.json').read_text())
    return files


# Runs exclusively as the new standard account. A first install never overwrites an existing one.
RECEIVE = """set -eu
umask 077
cd "$HOME"
dest="Library/Application Support/Ziggy"
test ! -e "Library/LaunchAgents/local.ziggy.hands-free.plist" || { echo 'Agent already installed.'; exit 1; }
mkdir -p "Library/Application Support"
test ! -e "$dest" && test ! -L "$dest" || { echo 'Existing installation preserved.'; exit 1; }
stage=$(mktemp -d "$HOME/Library/Application Support/.ziggy-setup.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
/usr/bin/tar -x -C "$stage" -f -
test -x "$stage/vlm/.venv/bin/python"
test -f "$stage/hands_free/enroll.py"
mv "$stage" "$dest"
trap - EXIT
cd "$dest"
./vlm/.venv/bin/python -IB hands_free/enroll.py
"""


def transfer(kit, selected, command):
    import io
    with subprocess.Popen(command, stdin=subprocess.PIPE) as p:
        try:
            with tarfile.open(fileobj=p.stdin, mode='w|', bufsize=1024*1024) as archive:
                archive.add(kit, arcname='.')
                for filename, content in selected.items():
                    blob = json.dumps(content, ensure_ascii=False).encode()
                    item = tarfile.TarInfo('vlm/data/'+filename)
                    item.size, item.mode = len(blob), 0o600
                    archive.addfile(item, io.BytesIO(blob))
        finally:
            p.stdin.close()
        if p.wait():
            raise RuntimeError('The transfer did not complete. Check the target account and available space.')


def install():
    if not Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome').is_file():
        raise ValueError('Install Chrome in Applications for all users first.')
    if os.geteuid() == 0:
        raise ValueError('Run this installer as yourself. Never launch it as root.')
    user = standard_account(input('Dedicated standard account short name [ziggy]: ').strip() or 'ziggy')
    if subprocess.run(['/bin/launchctl', 'print', 'gui/'+str(user.pw_uid)],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        raise ValueError('Log out of the dedicated account before installing.')
    print('Destination:', user.pw_dir)
    print('Anyone with access to that login could access its profile and settings.')
    print('The camera, microphone, fall checks and reminders start at login. Alerts are local simulations.')
    profile = input('Copy your current profile, reminder schedule and Reachy preferences? [y/N] ').lower() in ('y','yes')
    cloud = input('Copy the optional paid Gemini key and current setting to that account? [y/N] ').lower() in ('y','yes')
    if input('Type INSTALL to continue: ').strip() != 'INSTALL':
        print('Cancelled. Nothing changed.')
        return
    prepare()
    selected = settings(REPO / 'vlm/data', profile, cloud)
    print('macOS will request your administrator password in Terminal. Nothing is sent online.')
    subprocess.run(['/usr/bin/sudo','-v'], check=True)
    transfer(BUILD / 'bundle', selected, ['/usr/bin/sudo','-n','-H','-u',user.pw_name,
                                           '/bin/sh','-c',RECEIVE])
    print('Installed for the next login. FileVault, automatic login and power settings remain unchanged.')
    print('Sign out of your own account and sign into the dedicated one with a display attached first.')


if __name__ == '__main__':
    os.umask(0o077)
    if sys.argv[1:] == ['prepare']:
        prepare()
    elif sys.argv[1:] == ['install']:
        install()
    else:
        raise SystemExit('Use prepare or install')
