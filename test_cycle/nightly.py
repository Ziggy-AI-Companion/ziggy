"""Run today's frozen performance cohort; static dashboard updates throughout."""
import argparse,datetime,json,os,shutil,sys,tempfile,time,subprocess,hashlib,tarfile
from pathlib import Path
from checkpoint import ROOT,snap
from nightly_progress import Progress
D=Path(__file__).resolve().parent
def replay_rows(rows):
    # v1 tracker manifests called the verified digest 'sha'; the camera contract is 'sha256'.
    ready=[]
    for r in rows:
        digest=r.get('sha256',r.get('sha'))
        if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest) or ('sha' in r and r['sha']!=digest):
            raise ValueError(f"Invalid SHA-256 for {r.get('id','unknown clip')}; regenerate performance-rotation.json")
        ready.append(dict(r,sha256=digest,seconds=round(r['duration']*30)/30))
    return ready

def campaign(folder,scope,nights,plan,day,fresh):
    from nightly_progress import atomic
    path=folder/('resume-'+scope+'.json')
    fingerprint=hashlib.sha256(json.dumps(plan['nights'],sort_keys=True).encode()).hexdigest()
    if path.exists() and not fresh:
        state=json.loads(path.read_text())
        if not state['complete']:
            if state['playlist_sha256']!=fingerprint:raise ValueError('Rotation changed; use --fresh for a separate run.')
            return path,state
    state=dict(id=f'{scope}-{time.time_ns()}',date=str(day),checkpoint=snap(),playlist_sha256=fingerprint,nights=nights,
               planned=sum(len(plan['nights'][n-1]) for n in nights),finished={},runs={},complete=False)
    atomic(path,json.dumps(state));return path,state

def execute(folder,path,state,plan):
    from nightly_progress import atomic
    def save():atomic(path,json.dumps(state))
    cp=state['checkpoint'];archive=ROOT/'checkpoints'/cp['checkpoint']
    if not archive.is_file() or hashlib.sha256(archive.read_bytes()).hexdigest()!=cp['checksum']:
        raise ValueError('Saved checkpoint is missing or changed; refusing to resume.')
    for n in state['nights']:
        k=str(n)
        if k in state['finished']:continue
        rows=replay_rows(plan['nights'][n-1]);existing=folder/state['runs'][k] if k in state['runs'] else None
        progress=Progress(folder,state['date'],n,cp,rows,existing=existing,series=state)
        state['runs'][k]=progress.dir.name;save()
        try:
            pending=progress.rows
            if pending:
                duration=sum(r['seconds'] for r in pending)+60*(len(pending)-1)+92
                required=round(duration*30)*(640*480*1.5+6)
                print(f'Cohort {n}: {len(rows)-len(pending)} finalized, {len(pending)} to play; {duration/3600:.2f} playback hours.',flush=True)
                pre=subprocess.run([sys.executable,'-c','import mlx.core as m; assert m.metal.is_available()'],capture_output=True)
                if pre.returncode:raise RuntimeError('Metal unavailable; use native Mac Terminal.')
                if shutil.disk_usage(tempfile.gettempdir()).free<required+15e9:raise RuntimeError('Insufficient temporary space for remaining feed and reserve.')
                with tempfile.TemporaryDirectory() as checkout:
                    with tarfile.open(archive) as t:t.extractall(checkout,filter='data')
                    sys.path.insert(0,str(Path(checkout)/'live_fall_test'))
                    import run
                    run.HERE=Path(checkout)/'live_fall_test';run.APP=ROOT/'vlm';run.ARCHIVE=archive;run.continuous.GAP=60
                    rr=run.runclip(pending[0],progress.artifacts,sequence=pending,progress=progress,frozen=True)
                    run.dump(progress.artifacts/'report.json',rr)
                    progress.data['sessions'][-1].update(model_loads=rr['load_events'],unattributed_incidents=rr['unattributed_incident_ids'])
            complete=len(progress.data['cases'])==len(rows) and all(x.get('finalized') for x in progress.data['cases'].values())
            if not complete:raise RuntimeError('Not all rows finalized; resume this cohort.')
            progress.finish('complete with exceptions' if progress.data['workflow_counts']['unscored'] else 'complete')
            rollup=[{key:r.get(key) for key in ('id','positive','source','auto_observer_grade','classification','app_pass','signal_s','speech_s','reply_s','failure_stage')}|{'run':progress.dir.name} for r in progress.data['cases'].values()]
            state['finished'][k]={'counts':progress.data['workflow_counts'],'run':progress.dir.name,'played':len(progress.data['played_ids']),'rollup':rollup};save()
        except (Exception,KeyboardInterrupt) as e:
            progress.finish('interrupted' if isinstance(e,KeyboardInterrupt) else 'blocked',str(e) or 'User interrupted')
            print('Saved progress:',progress.dir,'·',progress.data['reason']);return 1
    state['complete']=True;save();return 0

def main():
    ap=argparse.ArgumentParser();group=ap.add_mutually_exclusive_group();group.add_argument('--night',type=int,choices=range(1,8));group.add_argument('--all',action='store_true')
    ap.add_argument('--fresh',action='store_true',help='Start a new series instead of resuming');ap.add_argument('--estimate',action='store_true')
    args=ap.parse_args();plan=json.loads((D/'performance-rotation.json').read_text());day=datetime.date.today()
    nights=list(range(1,8)) if args.all else [args.night or ((day-datetime.date.fromisoformat(plan['anchor'])).days%7+1)]
    if args.estimate:
        durations=[sum(r['seconds'] for r in replay_rows(plan['nights'][n-1]))+60*(len(plan['nights'][n-1])-1)+92 for n in nights]
        print(f'{sum(len(plan["nights"][n-1]) for n in nights)} files; {sum(durations)/3600:.2f} playback hours; largest camera file {max(durations)*30*(640*480*1.5+6)/1e9:.1f} GB.');return 0
    sys.path.insert(0,str(ROOT/'live_fall_test'));from background import lease
    folder=D/'nightly-runs';folder.mkdir(exist_ok=True)
    with lease('trial'):
        scope='all' if args.all else ('night-'+str(args.night) if args.night else 'daily')
        path,state=campaign(folder,scope,nights,plan,day,args.fresh)
        return execute(folder,path,state,plan)
if __name__=='__main__':
    try:sys.exit(main())
    except BlockingIOError:sys.exit('Another test holds the slot; no duplicate was started.')
