"""Run matched real-camera screens and confirm leading pairs on separate source files."""
import collections
import fcntl
import hashlib
import json
import math
import os
import random
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE/'results'
BENCH = ROOT/'vlm/safety_benchmark'
sys.path[:0] = [str(ROOT/'live_fall_test'), str(ROOT/'experiments/november13-cosmos')]
import cv2
import run
import continuous_rgb
from evaluate import read, save, sha

SPECS = read(HERE/'models.json')
OBSERVERS = ['gemma26','cosmos','gemma31','omni']
CHAT = ['gptoss','gemma12','muse']
REFERENCE = ('cosmos','balanced')


def ordinary(rows, group, subject, rng, nfall, ncontrol):
    out=[]
    for source in ['GMDCSA24','URFD']:
        for fall,n in [(True,nfall),(False,ncontrol)]:
            pool=[r for r in rows if r['source']==source and r['positive']==fall and
                  (source=='URFD' or any(f'Subject_{s}-' in r['id'] for s in subject))]
            chosen=rng.sample(sorted(pool,key=lambda x:x['id']),n)
            for r in chosen:
                rows.remove(r)
                out.append(dict(r,category='fall' if fall else 'ordinary',split=group))
    return out


def hazard(relative, kind, split):
    p=BENCH/'data'/relative
    cap=cv2.VideoCapture(str(p))
    fps=cap.get(cv2.CAP_PROP_FPS);n=0
    while cap.grab():n+=1
    cap.release()
    if fps<=0 or n<=0:raise ValueError(str(p))
    return dict(id=kind+'-'+p.stem, source='Bus Violence' if kind=='interaction' else 'FIRESENSE',
                positive=True,category=kind,split=split,path=str(p.relative_to(BENCH)),
                sha256=sha(p),seconds=(n/fps),fps=fps,frames=n)


def prepare():
    if (OUT/'protocol.json').exists():return read(OUT/'protocol.json')
    rng=random.Random(13112622)
    allrows=read(ROOT/'experiments/november13-cosmos/results/frozen/playlist.json')
    past=read(ROOT/'experiments/november13-observers/results/protocol.json')
    exclude={r['id'] for g in past['groups'] for r in g}
    exclude.update(r['id'] for r in read(ROOT/'experiments/november13-cosmos/results/cosmos-only-v4/frozen/quick-playlist.json'))
    rows=[r for r in allrows if r['id'] not in exclude and r['source'] in {'URFD','GMDCSA24'}]
    # Put two known system-level misses into the screen; validation files remain separate.
    past_misses=[next(r for r in allrows if r['id']==i) for i in ['urfd-fall-01','gmd-Subject_4-Fall-02']]
    screen=ordinary(rows,'screen',[1,4],rng,2,2)
    screen.extend(dict(r,category='fall',split='screen') for r in past_misses)
    screen+= [hazard(p,k,'screen') for p,k in [('firesense/fire/pos/posVideo10.869.avi','fire'),
             ('firesense/smoke/pos/testpos09.825.avi','smoke'),('bus-violence/Violence/VIOLENCE_424.mp4','interaction')]]
    holdout=ordinary(rows,'validation',[2,3],rng,4,3)
    holdout += [hazard(p,k,'validation') for p,k in [('firesense/fire/pos/posVideo3.872.avi','fire'),
                ('firesense/smoke/pos/testpos11.827.avi','smoke'),('bus-violence/Violence/VIOLENCE_37.mp4','interaction')]]
    extra=ordinary(rows,'extended',[2,3],rng,6,4)
    groups=dict(screen=screen,validation=holdout,extended=extra)
    for group in groups.values():
        rng.shuffle(group)
        for r in group:
            if sha(BENCH/r['path'])!=r['sha256']:raise ValueError(r['id'])
    entries=[r for g in groups.values() for r in g]
    assert len(entries)==len({r['sha256'] for r in entries})
    start=1794634789  # Start of authorized eight-hour window, UTC epoch; see override below.
    start=float(os.environ.get('OVERNIGHT_START', start))
    protocol=dict(groups=groups, seed=13112622, created=time.time(), start=start, deadline=start+8*3600,
                  git=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                  models=SPECS, gap=60, batch_size=5,
                  notes=['Real-camera staged falls only; two prior misses in screen, distinct validation sources.',
                         'Bus clips are staged camera views. FIRESENSE positives score flagging visible fire/smoke.',
                         'All arms use identical silent TTS volume at test speaker, real ASR and check-in controller.',
                         'Clip start, reviewed evidence age, and first badge are separate from acoustic measurements.'])
    save(OUT/'protocol.json',protocol)
    return protocol


def make_archive(protocol):
    dest=OUT/'test-app.tar.gz'
    if dest.exists():return dest
    with tempfile.TemporaryDirectory() as td:
        folder=Path(td)
        subprocess.run(['git','archive','-o',str(folder/'source.tar'),protocol['git'],'vlm'],cwd=ROOT,check=True)
        with tarfile.open(folder/'source.tar') as t:t.extractall(folder,filter='data')
        app=folder/'vlm'
        catalog=read(app/'models.json')
        for k,s in SPECS.items():
            snapshot=(OUT/'hf/hub'/('models--'+s['repo'].replace('/','--'))/'snapshots'/s['revision'])
            catalog[k]={**s,'local_path':str(snapshot)}
        save(app/'models.json',catalog)
        # Test-copy volume only. Native synthesis, process duration and completion controller stay active.
        p=app/'app.py';src=p.read_text();needle='speaker.stdin.write(body.text.encode("utf-8"))'
        assert src.count(needle)==1
        p.write_text(src.replace(needle,'speaker.stdin.write(("[[volm 0.0]] "+body.text).encode("utf-8"))'))
        with tarfile.open(dest.with_suffix('.tmp'),'w:gz') as t:t.add(app,arcname='vlm')
        dest.with_suffix('.tmp').replace(dest)
    return dest


def counts(stage, pair, protocol):
    folder=OUT/stage/'-'.join(pair)
    paths=sorted(folder.glob('batch-*/report.json'))
    clips=[]; loops=[]; unmatched=0
    source={r['id']:r for r in protocol['groups'][stage]}
    for p in paths:
        r=read(p);loops+=r['spoken_loops'];unmatched+=len(r['unattributed_incident_ids'])
        for c in r['clips']:
            entry=source[c['id']]
            clips.append(dict(id=c['id'],category=entry['category'],verified=bool(c['preview_verified']),
                              signal=bool(c['new_incidents']),reviews=c['reviews'],errors=c['safety_errors'],
                              start=c['source_start'],end=c['source_end'],signal_s=c['seconds_to_signal'],
                              incidents=len(c['new_incidents'])))
    signals=[c['signal_s'] for c in clips if c['category']=='fall' and c['signal_s'] is not None and c['verified']]
    def measure(group,flag):
        return sum(bool(c['verified'] and c['signal'])==flag for c in group)
    categories={}
    for kind in ['fall','fire','smoke','interaction','ordinary']:
        items=[c for c in clips if c['category']==kind]
        categories[kind]=dict(n=len(items),signals=measure(items,True))
    ok=sum(c['verified'] and c['reviews']>0 and
           ((c['category']=='ordinary' and not c['signal'] and not c['errors']) or
            (c['category']!='ordinary' and c['signal'])) for c in clips)
    return dict(pair=list(pair), n=len(clips), correct=ok, categories=categories,
                preview_failures=sum(not c['verified'] for c in clips),
                missing_reviews=sum(not c['reviews'] for c in clips),review_errors=sum(c['errors'] for c in clips),
                off_clip_incidents=unmatched, duplicates=sum(max(0,c['incidents']-1) for c in clips),
                reply_loops=len(loops), spoken_ok=sum(bool(e['passed']) for e in loops),
                clip_start_to_badge_median=statistics.median(signals) if signals else None, clips=clips)


def rank(x):
    c=x['categories']
    return (c['fall']['signals'],sum(c[k]['signals'] for k in ('fire','smoke','interaction')),
            -x['missing_reviews'],-c['ordinary']['signals'],-x['duplicates'],
            -(x['clip_start_to_badge_median'] if x['clip_start_to_badge_median'] is not None else 10000),
            -x['review_errors'])


def arm(stage, pair, protocol):
    group=protocol['groups'][stage]
    for i in range(0,len(group),protocol['batch_size']):
        batch=group[i:i+protocol['batch_size']]
        folder=OUT/stage/'-'.join(pair)/f'batch-{i//protocol["batch_size"]:02d}'
        if (folder/'report.json').exists():continue
        budget=2+sum(c['seconds'] for c in batch)+60*(len(batch)-1)+135
        if time.time()+budget>protocol['deadline']:return False
        folder.mkdir(parents=True,exist_ok=True)
        if (folder/'server.log').exists():
            prev=folder.with_name(folder.name+'-failed-'+str(time.time_ns()))
            folder.rename(prev);folder.mkdir()
        print('START',stage,pair,i,[r['id'] for r in batch],flush=True)
        save(OUT/'status.json',dict(stage=stage,pair=pair,first_index=i,start=time.time(),pid=os.getpid()))
        result=run.runclip(batch[0],folder,sequence=batch,frozen=True,vision_profile=pair[0],
                           conversation_profile=pair[1],monitor_reply_audio=False)
        if [c['id'] for c in result['clips']]!=[r['id'] for r in batch]:raise ValueError('Unexpected playback order')
        if not all(c['preview_verified'] for c in result['clips']):
            save(folder/'invalid-preview.json',result); raise RuntimeError('Invalid camera preview')
        save(folder/'report.json',result)
        print('BATCH',[(c['id'],c['outcome'],c['safety_errors']) for c in result['clips']],flush=True)
        save(OUT/stage/'-'.join(pair)/'summary.json',counts(stage,pair,protocol))
    return True


def available(k):return k not in SPECS or (OUT/(k+'.ready')).is_file()


def run_arm(stage,pair,protocol):
    failure=OUT/stage/'-'.join(pair)/'failure.json'
    if failure.exists():return False
    for i in range(2):
        try:return arm(stage,pair,protocol)
        except Exception as e:
            print('FAIL',stage,pair,repr(e),flush=True)
            if i or isinstance(e,RuntimeError) and 'load' in str(e).lower():
                save(failure,dict(error=repr(e),when=time.time()));return False
    return False


def main():
    import mlx.core as mx
    assert mx.metal.is_available()
    lock=(ROOT/'experiments/november13-continuous/results/gpu.lock').open('a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    p=prepare();run.ARCHIVE=make_archive(p)
    os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',VLM_REPLAY_HEADLESS='1')
    run.continuous.GAP=continuous_rgb.GAP=60
    run.continuous.make_feed=continuous_rgb.make_feed
    run.continuous.WATCH=continuous_rgb.WATCH
    run.continuous.summarize=continuous_rgb.summarize
    run.watch=lambda *args,**kwargs:None
    pending=[('gemma26','gptoss'),REFERENCE]+[(v,c) for c in CHAT for v in OBSERVERS if (v,c)!=('gemma26','gptoss')]
    while pending and time.time()<p['deadline']-3600:
        pair=next((pair for pair in pending if all(available(k) for k in pair)),None)
        if pair is None:time.sleep(15);continue
        pending.remove(pair);run_arm('screen',pair,p)
    summaries=[read(f) for f in (OUT/'screen').glob('*/summary.json')]
    complete=sorted([s for s in summaries if s['n']==len(p['groups']['screen'])],key=rank,reverse=True)
    picks=[tuple(s['pair']) for s in complete[:2]]
    for pair in [('gemma26','gptoss'),REFERENCE]:
        if pair not in picks and any(tuple(s['pair'])==pair for s in complete):picks.append(pair)
    save(OUT/'selection.json',dict(ranking=[s['pair'] for s in complete],validation=picks))
    for pair in picks:run_arm('validation',pair,p)
    valid=[read(f) for f in (OUT/'validation').glob('*/summary.json')]
    valid=sorted([s for s in valid if s['n']==len(p['groups']['validation'])],key=rank,reverse=True)
    for s in valid[:2]:run_arm('extended',tuple(s['pair']),p)
    save(OUT/'status.json',dict(stage='finished',when=time.time(),deadline=p['deadline']))
    print('FINISHED',flush=True)


if __name__=='__main__':main()
