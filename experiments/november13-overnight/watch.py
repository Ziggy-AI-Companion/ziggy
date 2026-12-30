"""Watch only this campaign. Save memory telemetry and reclaim the old idle app under pressure."""
import fcntl,json,os,re,signal,subprocess,time,urllib.request
from pathlib import Path
HERE=Path(__file__).resolve().parent
OUT=HERE/'results'

def cmd(args):return subprocess.check_output(args,text=True,stderr=subprocess.DEVNULL).strip()
def get(path):
    with urllib.request.urlopen('http://127.0.0.1:8766/'+path,timeout=2) as r:return json.load(r)
def main():
    lock=(OUT/'monitor.lock').open('a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    deadline=json.loads((OUT/'protocol.json').read_text())['deadline'];stopped=False
    while time.time()<deadline:
        try:
            status=json.loads((OUT/'status.json').read_text())
            memory=cmd(['memory_pressure','-Q']);pct=int(re.search(r'percentage: (\d+)%',memory).group(1))
            swap=cmd(['sysctl','-n','vm.swapusage'])
            row=dict(at=time.time(),stage=status.get('stage'),pair=status.get('pair'),index=status.get('first_index'),free_pct=pct,swap=swap)
            if pct<20 and not stopped:
                identity=cmd(['ps','-p','92719','-o','command='])
                safety=get('api/safety');state=get('api/status')
                if 'uvicorn record_server:app' in identity and '--port 8766' in identity and not safety.get('enabled') and state.get('phase')=='ready' and not state.get('speaking'):
                    active=False
                    for statusfile in (HERE.parents[1]/'live_observation/recordings').glob('*/manifest.json'):
                        try:
                            val=json.loads(statusfile.read_text())
                            if val.get('status') in {'recording','active'} and time.time()-statusfile.stat().st_mtime<600:active=True
                        except ValueError:pass
                    if not active:
                        os.kill(92719,signal.SIGTERM);row['released']='prior idle model app on 8766';stopped=True
            with (OUT/'memory.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
            if (OUT/'followup-status.json').is_file() and (OUT/'stress-status.json').is_file():break
        except (OSError,ValueError,subprocess.SubprocessError):pass
        time.sleep(30)
if __name__=='__main__':main()
