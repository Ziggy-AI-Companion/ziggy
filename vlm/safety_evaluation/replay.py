"""Causal offline replay through the app's actual workers, with isolated state.
Run using the native Mac Terminal for Metal. No speech, camera or external alerts.
"""
import argparse,collections,hashlib,json,math,sys,time,tempfile,statistics
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
BENCH=ROOT/'safety_benchmark'
OUT=Path(__file__).resolve().parent

def atomic(path,data):
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(data,indent=2));temp.replace(path)

def samples():
    data=[];seen=set()
    for name in ['pilot','expanded_candidates']:
        for row in json.loads((BENCH/'manifests'/f'{name}.json').read_text()):
            if row['id'] not in seen:seen.add(row['id']);data.append(row)
    return data

def reference_hashes():
    return {x['sha256'] for x in json.loads((ROOT/'dataset_examples.json').read_text())['examples']}

def partition(row):
    if row['sha256'] in reference_hashes():return 'reference_diagnostic'
    # Stable by group rather than result. Unknown synchronized views remain a stated limitation.
    group=row['source']+':'+row.get('group_id',row['id'])
    return 'validation' if int(hashlib.sha256(group.encode()).hexdigest()[:8],16)%5==0 else 'heldout'

def media_info(row):
    import cv2
    p=BENCH/row['path']
    if not p.exists():raise ValueError('Missing media')
    if p.suffix.lower() in {'.jpg','.png','.jpeg'}:
        im=cv2.imread(str(p))
        if im is None:raise ValueError('Invalid image')
        return dict(duration=0,kind='image',fps=0,frames=1)
    cap=cv2.VideoCapture(str(p))
    try:
        n=int(cap.get(cv2.CAP_PROP_FRAME_COUNT));fps=cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or n<2 or fps<=0:raise ValueError('Invalid video metadata')
        return dict(duration=(n-1)/fps,kind='video',fps=fps,frames=n)
    finally:cap.release()

def inventory():
    rows=[]
    for row in samples():
        try:info=media_info(row);error=None
        except Exception as e:info={};error=str(e)
        rows.append(dict(id=row['id'],source=row['source'],partition=partition(row),**info,error=error))
    result=dict(total=len(rows),by_source=dict(collections.Counter(r['source'] for r in rows)),
                by_kind=dict(collections.Counter(r.get('kind','unreadable') for r in rows)),
                by_partition=dict(collections.Counter(r['partition'] for r in rows)),
                media_seconds=sum(r.get('duration',0) for r in rows),samples=rows)
    atomic(OUT/'inventory.json',result);print(json.dumps({k:v for k,v in result.items() if k!='samples'}),flush=True)
    return result

def windows(row,info,span=12,only_end=None):
    """Only past frames at each four-second tick. Short clips get a terminal window."""
    import cv2
    from PIL import Image
    cap=None
    if info['kind']=='video':cap=cv2.VideoCapture(str(BENCH/row['path']))
    ends=([only_end] if only_end is not None else list(range(4,math.ceil(info['duration']),4))+[info['duration']])
    try:
        for end in sorted(set(ends)):
            if cap:
                start=max(0,end-span);count=min(8,max(2,int((end-start)*2)+1))
                times=sorted(set(math.floor((start+(end-start)*j/(count-1))*info['fps'])/info['fps'] for j in range(count)))
                images=[]
                for t in times:
                    cap.set(cv2.CAP_PROP_POS_FRAMES,min(info['frames']-1,round(t*info['fps'])));ok,bgr=cap.read()
                    if not ok:raise ValueError('Frame decode failed')
                    im=Image.fromarray(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB));im.thumbnail((960,960));images.append(im)
            else:
                im=Image.open(BENCH/row['path']).convert('RGB');im.thumbnail((960,960));images=[im];times=[0]
            yield end,images,times
    finally:
        if cap:cap.release()

def decode_audit():
    results=[]
    for n,row in enumerate(samples()):
        try:
            info=media_info(row);count=0;frame_count=0
            for end,images,times in windows(row,info):
                if times and max(times)>end+1e-6:raise ValueError('Future frame in causal window')
                if len(images)>8:raise ValueError('Unbounded sequence')
                count+=1;frame_count+=len(images)
            results.append(dict(id=row['id'],status='ok',windows=count,frames=frame_count))
        except Exception as e:results.append(dict(id=row['id'],status='error',error=str(e)))
        if (n+1)%100==0:print('Decoded',n+1,flush=True)
    atomic(OUT/'decode_audit.json',dict(total=len(results),passed=sum(r['status']=='ok' for r in results),results=results))
    print('Decode audit:',len(results),'cases;',sum(r['status']=='error' for r in results),'errors',flush=True)

def encode(im):
    import io,base64
    b=io.BytesIO();im.save(b,format='JPEG',quality=72)
    return 'data:image/jpeg;base64,'+base64.b64encode(b.getvalue()).decode()

def summarize():
    path=OUT/'replay_results.jsonl'
    rows=[json.loads(s) for s in path.read_text().splitlines()] if path.exists() else []
    # Resumed retries replace earlier failures for the same protocol/case/mode.
    rows=list({(r['signature'],r['id'],r['rag']):r for r in rows}.values())
    groups={}
    for r in rows:
        key=(r['signature'],r['partition'],r['source'],r['rag'])
        groups.setdefault(key,[]).append(r)
    report=[]
    for (signature,part,source,rag),rs in groups.items():
        valid=[r for r in rs if r['status']=='ok'];p=[r for r in valid if r['positive']];n=[r for r in valid if not r['positive']]
        tp=sum(r['detected'] for r in p);fp=sum(r['detected'] for r in n)
        redtp=sum(r['red_alert'] for r in p);redfp=sum(r['red_alert'] for r in n)
        negative_hours=sum(r['duration'] for r in n if r['kind']=='video')/3600
        latencies=[w['latency_ms'] for r in valid for w in r['windows']]
        report.append(dict(signature=signature,partition=part,source=source,rag=rag,total=len(rs),errors=len(rs)-len(valid),
          positive=len(p),negative=len(n),coverage=len(valid)/len(rs),
          conservative_recall=tp/sum(bool(r['positive']) for r in rs) if any(r['positive'] for r in rs) else None,
          accuracy_all_cases=(tp+len(n)-fp)/len(rs),checkin_or_alert_recall=tp/len(p) if p else None,
          accuracy=(tp+len(n)-fp)/len(valid) if valid else None,false_positive_clips=fp,
          precision=tp/(tp+fp) if tp+fp else None,red_alert_recall=redtp/len(p) if p else None,
          red_false_positive_clips=redfp,negative_hours=negative_hours,
          false_positive_clips_per_negative_hour=fp/negative_hours if negative_hours else None,
          mean_worker_ms=statistics.mean(latencies) if latencies else None))
    atomic(OUT/'summary.json',report)
    lines=['# App safety replay results','',f'Completed clip/mode runs: {len(rows)}.',
     'These are causal offline worker replays, not live-browser throughput tests. Images are a separate supplemental task.',
     'Dataset labels describe whole clips, not the exact action time or whether a check-in was appropriate.',
     'Reference diagnostics are excluded from heldout results. Same-subject/scene overlap can remain.',
     'Errors are reported separately, not counted as correct negatives. No claim of near-100% accuracy is warranted without results.','',
     '| Source | Partition | RAG | Runs | Errors | Recall (check-in or alert) | False-positive clips |',
     '|---|---|---|---:|---:|---:|---:|']
    for r in report:
        rec='—' if r['checkin_or_alert_recall'] is None else f"{r['checkin_or_alert_recall']:.1%}"
        lines.append(f"| {r['source']} | {r['partition']} | {r['rag']} | {r['total']} | {r['errors']} | {rec} | {r['false_positive_clips']} |")
    (OUT/'REPORT.md').write_text('\n'.join(lines)+'\n')

def run(args):
    import app as lab
    from safety import SafetyController
    from visual_history import VisualHistory
    from model_runtime import load_profile,ModelProfile
    import mlx.core as mx
    if not mx.metal.is_available():raise RuntimeError('Metal GPU unavailable')
    signature=hashlib.sha256(b''.join((ROOT/f).read_bytes() for f in ['app.py','safety.py','dataset_rag.py','dataset_examples.json','conversation_policy.py','model_runtime.py','visual_history.py','models.json'])+Path(__file__).read_bytes()+(BENCH/'manifests/pilot.json').read_bytes()+(BENCH/'manifests/expanded_candidates.json').read_bytes()).hexdigest()
    lab.engine=load_profile(ModelProfile(mode='split',vision='cosmos',conversation='balanced'))
    if lab.dataset_rag.error:raise RuntimeError(lab.dataset_rag.error)
    result_file=OUT/'replay_results.jsonl'
    old=[json.loads(s) for s in result_file.read_text().splitlines()] if result_file.exists() else []
    done={(r['id'],r['rag']) for r in old if r['signature']==signature and r['status']=='ok'}
    selected=[r for r in samples() if args.partition=='all' or partition(r)==args.partition]
    if args.limit:selected=selected[:args.limit]
    for row in selected:
        for rag in [False,True]:
            if (row['id'],rag) in done:continue
            started=time.time();record=dict(id=row['id'],source=row['source'],positive=row['positive'],target=row['target'],partition=partition(row),rag=rag,signature=signature,status='error',windows=[])
            try:
                info=media_info(row);record.update(info);base=time.time()-info['duration']-1
                with tempfile.TemporaryDirectory(prefix='replay-',dir=OUT) as scratch:
                    work=Path(scratch);clock=[base]
                    lab.safety=SafetyController(work/'incidents.json',clock=lambda:clock[0]);lab.safety.enable(True);lab.safety.dataset_rag_enabled=rag
                    lab.visual_history=VisualHistory(work/'history.sqlite3')
                    captured=[];lab.metrics=lambda r:captured.append(r)
                    for end,images,times in windows(row,info):
                        clock[0]=base+end;captured.clear()
                        fs=[lab.TimedFrame(frame=encode(im),captured_at=base+t) for im,t in zip(images,times)]
                        lab.begin('running');lab.safety_worker(frames=fs)
                        if lab.state['phase']=='error':
                            record['failed_window']={'end':end,'trace':(lab.state.get('result') or {}).get('safety_trace'),'diagnostics':list(captured)}
                            raise RuntimeError(lab.state['error'])
                        assessment=lab.safety.snapshot()['last_assessment']
                        reasoning=next((r for r in captured if r.get('kind')=='safety_reasoning'),{})
                        worker=next((r for r in captured if r.get('kind')=='safety_review'),{})
                        record['windows'].append(dict(end=end,assessment=assessment,action=reasoning.get('action'),latency_ms=worker.get('total_ms',0),example_ids=reasoning.get('dataset_example_ids',[])))
                        # Run the app's ordinary caption worker to supply prior memory on the next tick.
                        _,memory_images,memory_times=next(windows(row,info,span=4,only_end=end))
                        recent=[(lab.TimedFrame(frame=encode(im),captured_at=base+t),im) for im,t in zip(memory_images,memory_times)]
                        body=lab.AnalyzeRequest(background=True,captured_at=base+end,frames=[f for f,_ in recent],max_tokens=160,prompt='Record visible actions and changes first, then portable-object locations.')
                        lab.begin('running');lab.analyze_worker(body,[im for _,im in recent])
                        if lab.state['phase']=='error':raise RuntimeError('Action-memory worker failed')
                    if lab.safety.storage_error:raise RuntimeError('Replay incident storage failed')
                    actions=[w['action'] for w in record['windows']]
                    record.update(status='ok',detected=any(a in {'check_in','alert'} for a in actions),red_alert='alert' in actions)
            except Exception as exc:record['error']=str(exc)
            record['elapsed_seconds']=round(time.time()-started,3)
            with result_file.open('a') as f:f.write(json.dumps(record)+'\n')
            summarize();atomic(OUT/'progress.json',dict(last_id=row['id'],rag=rag,status=record['status'],signature=signature))
            print(row['id'],rag,record['status'],record.get('detected'),flush=True)
    summarize()
    print('Replay finished. After reviewing the report, remember to clean up unneeded test files and downloads; nothing was deleted automatically.',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--inventory',action='store_true');parser.add_argument('--report',action='store_true');parser.add_argument('--decode-audit',action='store_true');parser.add_argument('--limit',type=int);parser.add_argument('--partition',choices=['all','validation','heldout','reference_diagnostic'],default='all');args=parser.parse_args()
    try:
        if args.inventory:inventory()
        elif args.report:summarize()
        elif args.decode_audit:decode_audit()
        else:run(args)
    except Exception as exc:
        atomic(OUT/'run_blocker.json',dict(error=str(exc),time=time.time(),instruction='Run Run-Safety-Replay.command from native Mac Terminal with the live app stopped to release GPU memory.'))
        raise
