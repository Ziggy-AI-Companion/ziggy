"""User-installed, fixed-purpose macOS replay launcher. No network listener or command payload."""
import argparse, contextlib, fcntl, json, os, plistlib, subprocess, sys, time, uuid
from pathlib import Path
D=Path(__file__).resolve().parent
B=D/'background-state'; Q=B/'pending'; REQ=Q/'run'; LABEL='local.vlm.replay-campaign'
PLIST=Path.home()/'Library/LaunchAgents'/(LABEL+'.plist')
DOMAIN=f'gui/{os.getuid()}'
def dirs():
    B.mkdir(mode=0o700,exist_ok=True);Q.mkdir(mode=0o700,exist_ok=True)
def config():
    return dict(Label=LABEL,ProgramArguments=[str(D.parent/'vlm/.venv/bin/python'),str(Path(__file__).resolve()),'dispatch'],
                QueueDirectories=[str(Q)],WorkingDirectory=str(D),StandardOutPath=str(B/'worker.log'),StandardErrorPath=str(B/'worker.log'),ProcessType='Interactive',ThrottleInterval=10)
def service_running():
    return subprocess.run(['launchctl','print',DOMAIN+'/'+LABEL],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
def save(state):
    p=B/'status.json'; tmp=B/('status-'+uuid.uuid4().hex);tmp.write_text(json.dumps(dict(updated=time.time(),**state),indent=2));tmp.replace(p)
@contextlib.contextmanager
def lease(name):
    dirs()
    with (B/(name+'.lock')).open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:yield
        finally:fcntl.flock(f,fcntl.LOCK_UN)
def busy():
    try:
        with lease('campaign'):pass
    except BlockingIOError:return True
    # Also recognize a run launched before locks were introduced.
    d=max((D/'campaigns').glob('[0-9]*'),default=None)
    if d:
        data=json.loads((d/'comparison.json').read_text()) if (d/'comparison.json').exists() else {}
        if data.get('status') not in ('blocked','complete'):
            last=max([d.stat().st_mtime]+[p.stat().st_mtime for p in d.glob('*')])
            return time.time()-last<600
    return False
def status():
    dirs();p=B/'status.json'
    d=max((D/'campaigns').glob('[0-9]*'),default=None)
    print(json.dumps(dict(installed=service_running(),pending=REQ.exists(),campaign_busy=busy(),
        worker=json.loads(p.read_text()) if p.exists() else None,
        latest_campaign=d.name if d else None,last_review_age_s=round(time.time()-(d/'live.jsonl').stat().st_mtime) if d and (d/'live.jsonl').exists() else None),indent=2))
def queue():
    dirs()
    if not service_running():raise SystemExit('Enable the replay launcher in native Terminal first.')
    if busy():raise SystemExit('Campaign already active; no duplicate was queued.')
    try:
        with REQ.open('x'):pass
    except FileExistsError:print('Already queued.');return
    print('Queued one replay campaign.')
def dispatch():
    dirs()
    if not REQ.exists():return
    REQ.unlink()
    if busy():save(dict(state='skipped',reason='Another campaign is active'));return
    save(dict(state='running'))
    with (B/'campaign.log').open('a') as log:
        r=subprocess.run(['/usr/bin/caffeinate','-i',sys.executable,str(D/'investigate.py')],cwd=D,stdout=log,stderr=subprocess.STDOUT)
    save(dict(state='complete' if r.returncode==0 else 'blocked',exit_code=r.returncode))
    # Notification is local, best effort; status.json remains authoritative.
    message='Replay campaign complete.' if r.returncode==0 else 'Replay campaign blocked; see campaign.log.'
    subprocess.run(['/usr/bin/osascript','-e',f'display notification "{message}" with title "VLM replay"'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def main():
    p=argparse.ArgumentParser();p.add_argument('operation',choices=['enable','disable','queue','dispatch','status','validate']);op=p.parse_args().operation
    if op=='validate':
        assert plistlib.loads(plistlib.dumps(config()))==config()
        assert Path(config()['ProgramArguments'][0]).is_file()
        print('LaunchAgent configuration validated.');return
    if op=='status':return status()
    if op=='queue':return queue()
    if op=='dispatch':return dispatch()
    if op=='disable':
        if busy():raise SystemExit('Wait for the active campaign before disabling the launcher.')
        if service_running():subprocess.run(['launchctl','bootout',DOMAIN+'/'+LABEL],check=True)
        PLIST.unlink(missing_ok=True);REQ.unlink(missing_ok=True);return
    dirs()
    if PLIST.is_symlink():raise SystemExit('Refusing to overwrite symlink.')
    if PLIST.exists() and plistlib.loads(PLIST.read_bytes())!=config():raise SystemExit('Different LaunchAgent already exists at '+str(PLIST))
    PLIST.parent.mkdir(parents=True,exist_ok=True);PLIST.write_bytes(plistlib.dumps(config()));PLIST.chmod(0o600)
    if not service_running():subprocess.run(['launchctl','bootstrap',DOMAIN,str(PLIST)],check=True)
    print('Enabled. No test was started. Future on-demand requests use background.py queue.')
if __name__=='__main__':main()
