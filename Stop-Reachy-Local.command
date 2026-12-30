#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec vlm/.venv/bin/python -Bs - <<'PY'
import json,os,signal,subprocess
from pathlib import Path
p=Path('experiments/reachy-official/.runtime/status.json')
if not p.is_file():raise SystemExit('No active trial.')
status=json.loads(p.read_text())
if 'stopped' in status['events']:raise SystemExit('The trial is already stopped.')
pid=status['pid']
cmd=subprocess.run(['/bin/ps','-p',str(pid),'-o','command='],text=True,capture_output=True).stdout
if 'experiments/reachy-official/run.py' not in cmd or '--login' in cmd:
    raise SystemExit('No matching trial process.')
cwd=subprocess.check_output(['/usr/sbin/lsof','-a','-p',str(pid),'-d','cwd','-Fn'],text=True).splitlines()
if 'n'+str(Path.cwd()) not in cwd:raise SystemExit('Trial folder did not match.')
os.kill(pid,signal.SIGINT)
print('Stopping the local Reachy trial.')
PY
