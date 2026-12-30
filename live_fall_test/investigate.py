"""Bounded native-Mac replay campaign: trace, diagnose, compare, report."""
import json,subprocess,sys,time,threading
from background import lease
from pathlib import Path
D=Path(__file__).resolve().parent
def write(p,data):
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(data,indent=2));tmp.replace(p)
def follow(run,stop,log):
    pos=0;started=time.time();latest=None;count=0;last_write=0;last_health=None
    while True:
        path=run/'evidence/reviews.jsonl'
        if path.exists():
            with path.open() as f:
                f.seek(pos)
                while True:
                    line=f.readline()
                    if not line.endswith('\n'):break
                    pos=f.tell();r=json.loads(line);t=r['trace']
                    row=dict(at=r['recorded_at'],job=t.get('job'),action=t.get('final_action'),disposition=t.get('disposition'),frames_used=len(t.get('observer_indices',r['samples'])),total_ms=t.get('total_ms'))
                    latest=r['recorded_at'];count+=1
                    with log.open('a') as out:out.write(json.dumps(row)+'\n')
                    if row['action'] in ('check_in','alert'):print('Live decision:',row,flush=True)
        now=time.time();age=now-(latest or started)
        health='stalled' if age>600 else 'reviewing' if latest else 'starting'
        if now-last_write>=5 or stop.is_set() or last_health!=health:
            write(log.parent/'health.json',dict(run=str(run),observed_at=now,last_review_at=latest,reviews=count,health=health,trace_age_seconds=round(age,1)))
            if health=='stalled' and last_health!='stalled':print('No new review for ten minutes:',run,flush=True)
            last_write=now;last_health=health
        if stop.is_set():break
        stop.wait(.5)
def trial(suite,sampler,campaign):
    cmd=[sys.executable,str(D/'run.py'),'--gap-seconds','60','--sampler',sampler,'--suite',suite]
    run=None; stop=threading.Event(); watch=None
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1) as proc:
        try:
            for line in proc.stdout:
                print(line.rstrip(),flush=True)
                if line.startswith('RUN_DIRECTORY:'):
                    run=Path(line.split(':',1)[1].strip())
                    watch=threading.Thread(target=follow,args=(run,stop,campaign/'live.jsonl'),daemon=True);watch.start()
            rc=proc.wait()
        finally:
            stop.set()
            if watch:watch.join(2)
            if proc.poll() is None:proc.terminate()
    if run is None or not (run/'scorecard.json').exists():raise RuntimeError(f'{suite}/{sampler}: no scored run ({run}, exit {rc})')
    s=json.loads((run/'scorecard.json').read_text());r=json.loads((run/'report.json').read_text())
    small=[c['clip'] for c in s['clips'] if c['classification']=='FN' and c['in_clip_frame_appearances']>0]
    return dict(run=str(run),suite=suite,sampler=sampler,score=s,repeat_pairs=r['verified_repeat_pairs'],gap_incidents=r['unattributed_incident_ids'],misses_with_sampled_frames=small,complete=(rc==0 and s['counts']['unscored']==0 and s['successful_traces']==s['successful_review_metrics'] and s['traced_reviews']>0))
def main():
    camp=D/'campaigns'/time.strftime('%Y%m%d-%H%M%S');camp.mkdir(parents=True)
    state={'status':'running','trials':[]};report=camp/'comparison.json'
    write(report,state)
    try:
        for sampler in ('uniform','motion'):
            for suite in ('falls','daily'):
                state['active_trial']={'suite':suite,'sampler':sampler,'started':time.time()};write(report,state)
                row=trial(suite,sampler,camp);state['trials'].append(row);write(report,state)
                if not row['complete']:raise RuntimeError('Incomplete or unscored trials; resolve evidence coverage before comparing.')
            if sampler=='uniform' and not state['trials'][0]['misses_with_sampled_frames']:break
        state['status']='complete'
        if len(state['trials'])==4:
            a,b,c,d=state['trials']
            state['candidate_comparison']={'change_in_fall_detections':c['score']['counts']['TP']-a['score']['counts']['TP'],'change_in_nonfall_interruptions':d['score']['counts']['FP']-b['score']['counts']['FP'],'uniform_detected_latency':a['score']['clip_start_to_visible_signal'],'motion_detected_latency':c['score']['clip_start_to_visible_signal']}
        state['note']='No candidate automatically promoted. Five clips per suite are development evidence, not general safety validation.'
    except (KeyboardInterrupt,RuntimeError) as e:
        state.update(status='blocked',reason=str(e) or 'interrupted')
    finally:state.pop('active_trial',None);write(report,state);print('Campaign report:',report,flush=True)
    return int(state['status']!='complete')
if __name__=='__main__':
    try:
        with lease('campaign'):sys.exit(main())
    except BlockingIOError:sys.exit('Another replay campaign is active.')

