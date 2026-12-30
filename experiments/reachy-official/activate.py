"""Switch only the existing Ziggy LaunchAgent. Distribute as the two standard users."""
import base64
import json
import os
from pathlib import Path
import pwd
import shlex
import subprocess
import sys
import zlib

# This is executed exclusively as the standard Ziggy user. Do not run package
# setup, extraction, or any part of the app as an administrator.
RECEIVER = r'''
import hashlib,os,sys,json,plistlib,pwd,re,subprocess,tarfile,tempfile
from pathlib import Path
os.umask(0o077)
action,version=sys.argv[1:3]
uid=os.getuid()
def need(p,msg):
    if not p: raise SystemExit(msg)
need(action in ('enable','update','restore','status') and re.fullmatch(r'[0-9a-f]{14}',version),'Unexpected update')
real=len(sys.argv)==3
if real:
    need(uid>=501 and pwd.getpwuid(uid).pw_name=='ziggy' and 'admin' not in subprocess.check_output(['/usr/bin/id','-Gn'],text=True).split(),'Use only from the standard account')
home=Path(pwd.getpwuid(uid).pw_dir) if real else Path(sys.argv[3])
# launchctl and APFS copies must run in a directory the target user can enter.
os.chdir(home)
original=home/'Library/Application Support/Ziggy'
area=home/'Library/Application Support/Native Ziggy'
release=area/version
agent=home/'Library/LaunchAgents/local.ziggy.hands-free.plist'
fallback=area/'previous-startup.plist'
def offline():
    if real and action!='status':
        need(subprocess.run(['/bin/launchctl','print','gui/'+str(uid)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode!=0,'Sign out of the ziggy account before changing startup.')
def owned(f):
    need(f.is_file() and f.resolve()==f and f.stat().st_uid==uid,'Unexpected file '+f.name)
def verify(folder):
    owned(folder/'official/login.json')
    meta=json.loads((folder/'official/login.json').read_text())
    hashes=meta['files']
    expected=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()[:14]
    need(expected==version==meta['version'],'Wrong package')
    need('official/run.py' in hashes and not (folder/'vlm/data').exists(),'Unexpected payload')
    for name,digest in hashes.items():
        path=folder/name
        need(path.resolve().is_relative_to(folder),'Unexpected package path')
        owned(path)
        need(hashlib.sha256(path.read_bytes()).hexdigest()==digest,'Package mismatch for '+name)
    print('Verified release files:',len(hashes))
def put(file,data):
    with tempfile.NamedTemporaryFile(dir=file.parent,delete=False) as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name,file)
def stock(job):
    args=job['ProgramArguments']
    return args[0]==str(original/'vlm/.venv/bin/python') and args[-1]==str(original/'hands_free/start.py')
def trial(job):
    args=job['ProgramArguments']
    return (len(args)==4 and Path(args[0]).parent.parent.parent.parent.parent==area
            and args[-1]=='--login' and args[-2].endswith('/official/run.py'))
offline()
owned(original/'installed')
owned(agent)
data=agent.read_bytes()
job=plistlib.loads(data)
need(job.get('Label')=='local.ziggy.hands-free' and job.get('KeepAlive') and job.get('RunAtLoad'),'Unexpected startup configuration')
need(stock(job) or trial(job),'Preserving unfamiliar login job')
area.mkdir(mode=0o700,exist_ok=True)
need(area.resolve()==area and area.stat().st_uid==uid,'Unexpected installation location')
if action=='status':
    print('CURRENT', 'Reachy local' if trial(job) else 'original Ziggy')
    raise SystemExit(0)
if action=='restore':
    if stock(job):print('Original startup already selected');raise SystemExit(0)
    owned(fallback)
    new=fallback.read_bytes()
    need(stock(plistlib.loads(new)),'Invalid backup')
else:
    need(not job.get('Disabled') and all(job.get('EnvironmentVariables',{}).get(k,'0')=='0' for k in
         ('NATIVE_ZIGGY_START_MUTED','NATIVE_ZIGGY_PAUSED')) and
         job.get('EnvironmentVariables',{}).get('NATIVE_ZIGGY_FOLLOW','1')!='0','Check existing startup settings')
    if action=='update':
        need(trial(job),'The official app must already be installed.')
        source=Path(job['WorkingDirectory'])
        need(source.parent==area and source.resolve()==source and
             str(source/'official/run.py')==job['ProgramArguments'][-2],'Unknown source release')
        owned(source/'official/login.json')
        need(json.loads((source/'official/login.json').read_text())['version']==source.name,'Unrecognized release')
    if not release.exists():
        with tempfile.TemporaryDirectory(dir=area) as folder:
            stage=Path(folder)
            # V3 changes both the speech environment and the reminder scheduler.
            # Use a fresh runtime and keep the old release intact for rollback.
            with tarfile.open(fileobj=sys.stdin.buffer,mode='r|',bufsize=1024*1024) as archive:
                archive.extractall(folder,filter='data')
            verify(stage)
            os.rename(stage,release)
    else:
        # Consume the pipe even on retry, so the transfer never reports a broken pipe.
        while sys.stdin.buffer.read(1024*1024): pass
        verify(release)
    need(release.resolve()==release,'Unexpected package')
    python=release/'vlm/.venv/bin/python'
    run=release/'official/run.py'
    owned(run)
    need(python.resolve().is_relative_to(release) and python.is_file(),'Unexpected interpreter')
    for name in ('care-profile.json','companion.json'):
        owned(original/'vlm/data'/name)
    if real:
        result=subprocess.run([python,'-Bs',release/'official/preflight.py'],cwd=release,env={'HOME':str(home),'USER':'ziggy','PATH':'/usr/bin:/bin:/usr/sbin:/sbin'},capture_output=True,text=True,timeout=370)
        if result.returncode or 'PACKAGE_READY' not in result.stdout:
            print((result.stderr or 'No preflight result')[-650:])
            raise SystemExit('Package verification failed. Previous login preserved.')
        print('V3 preflight passed under the Ziggy account. Gemma 12B and Whisper Auto ready.')
    if real:
        config=original/'vlm/data/gemini-config.json'
        settings=json.loads(config.read_text()) if config.is_file() else {}
        ready=all(settings.get(k) for k in ('api_key','enabled','paid_usage_authorized'))
        profile=json.loads((original/'vlm/data/care-profile.json').read_text()).get('profile',{})
        print('Saved location:',bool(profile.get('location')),'Optional public lookups:',bool(ready),
              'Reminders:',len(profile.get('reminders') or []))
    if stock(job): put(fallback,data)
    owned(fallback)
    need(stock(plistlib.loads(fallback.read_bytes())),'Original startup backup missing')
    if trial(job) and job.get('WorkingDirectory')!=str(release):
        old=Path(job['WorkingDirectory'])
        need(old.parent==area and re.fullmatch('[0-9a-f]{14}',old.name),'Unexpected current release')
        backup=area/('startup-before-'+version+'.plist')
        if not backup.exists(): put(backup,data)
        owned(backup)
        need(backup.read_bytes()==data,'Existing rollback file differs from current startup')
        print('Previous login release:',old.name)
    job['ProgramArguments']=[str(python),'-Bs',str(run),'--login']
    job['WorkingDirectory']=str(release)
    need(trial(job),'Wrong program path')
    new=plistlib.dumps(job)
offline()
need(agent.read_bytes()==data,'Startup setting changed during update')
put(agent,new)
try:
    need(plistlib.loads(agent.read_bytes())==plistlib.loads(new),'Startup verification failed')
    if real:subprocess.run(['/usr/bin/plutil','-lint',str(agent)],check=True,capture_output=True)
except BaseException:
    put(agent,data)
    raise
print('REACHY_LOGIN_READY' if action in ('enable','update') else 'ORIGINAL_LOGIN_RESTORED')
if action in ('enable','update'):
    print('Selected release:',version,'RunAtLoad:',bool(job['RunAtLoad']),'KeepAlive:',bool(job['KeepAlive']))
'''


def command(action,version):
    account=pwd.getpwnam('ziggy')
    old=Path(account.pw_dir)/'Library/Application Support/Ziggy/vlm/.venv/bin/python'
    receiver=base64.b64encode(zlib.compress(RECEIVER.encode())).decode('ascii')
    program='import base64,zlib;exec(zlib.decompress(base64.b64decode('+repr(receiver)+')))'
    args=['/usr/bin/sudo','-n','-H','-u','ziggy',str(old),'-IB','-c',program,action,version]
    target=shlex.join(args)
    if action not in ('enable','update'):return target
    from bundle import KIT
    src=KIT/version
    if not src.is_dir() or not src.resolve().is_relative_to(KIT):raise RuntimeError('Missing private install kit')
    sender=['/usr/bin/sudo','-n','-H','-u',pwd.getpwuid(os.getuid()).pw_name,
            '/usr/bin/tar','--no-xattrs','--no-mac-metadata','-C',str(src),'-cf','-',
            'official','vlm']
    # Never make the installer world-readable. Only the data pipe crosses accounts.
    return shlex.join(sender)+' | '+target


def main(action):
    import re
    if action not in ('enable','update','restore','status') or os.getuid()==0:raise SystemExit(1)
    version='00000000000000'
    if action in ('enable','update'):
        from bundle import prepare
        kit=prepare()
        version=kit.name
        if not re.fullmatch('[a-f0-9]{14}',version):raise SystemExit(1)
    line=command(action,version)
    purpose={'enable':'Back up Ziggy’s login setting and start the official local Reachy conversation with video checks at the next Ziggy login.',
             'update':'Make Native Ziggy V3 start at the next Ziggy login. Keep the saved profile and previous startup release.',
             'restore':'Restore the previous Ziggy automatic login application.',
             'status':'Check the app selected for Ziggy login.'}[action]
    code='do shell script '+json.dumps(line,ensure_ascii=False)+' with prompt '+json.dumps(purpose,ensure_ascii=False)+' with administrator privileges'
    code='with timeout of 1200 seconds\n'+code+'\nend timeout'
    result=subprocess.run(['/usr/bin/osascript','-'],cwd='/',input=code,text=True,capture_output=True)
    if result.returncode:
        print((result.stderr or 'Approval did not complete')[-900:],file=sys.stderr)
        raise SystemExit(1)
    print(result.stdout.strip())


if __name__=='__main__':
    main(sys.argv[1])
