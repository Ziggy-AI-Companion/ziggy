"""Frozen local black-box regression. Resume completed batches; never use live code edits."""
import argparse
import fcntl
import hashlib
import json
import os
import random
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=HERE/'results'/'cosmos-only-v4'
SOURCE=Path(os.environ.get('ZIGGY_LEGACY_DATA_ROOT',ROOT))
PLAYLIST=SOURCE/'experiments/04-endpoint-first/results/nightly1030-canary-v1/frozen/playlist.json'

def read(path):return json.loads(path.read_text())
def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(data,indent=2));temp.replace(path)
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()

def prepare():
    frozen=OUT/'frozen';frozen.mkdir(parents=True,exist_ok=True)
    if (frozen/'protocol.json').exists():return read(frozen/'protocol.json')
    rows=[r for group in read(PLAYLIST)['nights'] for r in group]
    missed=set()
    for report in (ROOT/'reports').glob('*.json'):
        for r in read(report).get('per_clip',[]):
            if any(isinstance(v,dict) and v.get('classification')=='FN' for v in r.values()):missed.add(r['id'])
    assert len(rows)==1030 and len(missed)==171
    # Prioritize every recorded missed fall, then cover the rest without duplicates.
    rows.sort(key=lambda r:(r['id'] not in missed,r['cohort']))
    for r in rows:
        source=ROOT/'vlm/safety_benchmark'/r['path']
        assert source.is_file() and sha(source)==r['sha256'],r['id']
    files=subprocess.check_output(['git','ls-files','vlm'],cwd=ROOT,text=True).splitlines()
    files+=['vlm/cosmos_safety.py']
    files=sorted(set(p for p in files if (ROOT/p).is_file() and not (ROOT/p).is_symlink()))
    with tarfile.open(frozen/'candidate.tar.gz','w:gz') as tar:
        for name in files:tar.add(ROOT/name,arcname=name,recursive=False)
    with (frozen/'main.tar.gz').open('wb') as f:
        subprocess.run(['git','archive','--format=tar.gz','main','vlm'],cwd=ROOT,stdout=f,check=True)
    save(frozen/'playlist.json',rows)
    save(frozen/'historical.json',read(ROOT/'reports/combined1030.json'))
    protocol={'branch':'November-13th','created':time.time(),'files':len(rows),'all_prior_misses':sorted(missed),
              'missed_files':len(missed),'gap_seconds':60,'batch_size':10,
              'source_hashes':{p:sha(ROOT/p) for p in files},
              'archives':{p.name:sha(p) for p in frozen.glob('*.tar.gz')},
              'limits':['Historical nightly baseline is reused; case order prioritizes previous misses.',
                        'Clip-start latency is not fall-onset latency. No onset annotations exist for the full dataset.',
                        'Neutral 60-second gaps permit backlog drainage; continuous room test is required separately.',
                        'Combined historical canary results mix builds; fresh main smoke is a separate comparison.']}
    save(frozen/'protocol.json',protocol);return protocol

def publish(protocol, arm="candidate", planned=1030):
    historical={r['id']:r for r in read(OUT/'frozen/historical.json')['per_clip']}
    rows={r['id']:r for r in read(OUT/'frozen/playlist.json')}
    baseline_path=PLAYLIST.with_name('baseline-scores.json')
    baseline={r['id']:r for r in read(baseline_path)}
    cases=[]
    for p in sorted((OUT/arm).glob('batch-*/report.json')):
        for c in read(p)['clips']:
            valid=c['preview_verified'] and c['reviews']>0 and not c.get('safety_errors') and not c.get('incident_without_signal')
            positive=rows[c['id']]['positive'];detected=bool(c['new_incidents'])
            score=('TP' if detected else 'FN') if positive else ('FP' if detected else 'TN')
            cases.append({'id':c['id'],'classification':score if valid else 'unscored',
                          'baseline':historical[c['id']]['baseline']['classification'],
                          'previous_canary':historical[c['id']]['canary']['classification'],
                          'baseline_signal_seconds':baseline[c['id']].get('signal_s'),
                          'candidate_signal_seconds':c.get('seconds_to_signal'),
                          'result':c,'previously_missed':c['id'] in protocol['all_prior_misses']})
    from collections import Counter
    result={'completed':len(cases),'planned':planned,'previous_misses_completed':sum(c['previously_missed'] for c in cases),
            'counts':dict(Counter(c['classification'] for c in cases)),
            'matched_baseline':dict(Counter(c['baseline'] for c in cases)),
            'baseline_detection_regressions':[c['id'] for c in cases if c['baseline']=='TP' and c['classification']=='FN'],
            'baseline_recoveries':[c['id'] for c in cases if c['baseline']=='FN' and c['classification']=='TP'],
            'cases':cases,'limitations':protocol['limits']+(['20-file development screen; only 12 of 171 historical misses are included.'] if planned==20 else []),'updated':time.time()}
    import statistics
    common=[c for c in cases if c['classification']=='TP' and c['baseline']=='TP'
            and c['baseline_signal_seconds'] is not None and c['candidate_signal_seconds'] is not None]
    result['matched_detected_fall_latency']={'n':len(common),
        'baseline_median_seconds':statistics.median(c['baseline_signal_seconds'] for c in common) if common else None,
        'candidate_median_seconds':statistics.median(c['candidate_signal_seconds'] for c in common) if common else None,
        'definition':'From rendered clip start to visible check-in; not annotated fall onset.'}
    result['baseline_scores_sha256']=sha(baseline_path)
    save(OUT/'comparison.json',result);return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--prepare-only',action='store_true')
    parser.add_argument('--smoke',action='store_true');parser.add_argument('--quick',action='store_true');parser.add_argument('--full',action='store_true');args=parser.parse_args()
    if not any([args.smoke,args.quick,args.full,args.prepare_only]):parser.error('Choose --quick, --smoke or explicitly --full')
    OUT.mkdir(parents=True,exist_ok=True)
    lock=(OUT/'run.lock').open('a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',DO_NOT_TRACK='1')
    protocol=prepare()
    if args.prepare_only:print(json.dumps({k:protocol[k] for k in ['files','missed_files','gap_seconds']}));return
    for name,digest in protocol['archives'].items():assert sha(OUT/'frozen'/name)==digest
    import mlx.core as mx
    assert mx.metal.is_available(),'Metal unavailable'
    sys.path.insert(0,str(ROOT/'live_fall_test'))
    import run,continuous_rgb
    run.APP=ROOT/'vlm';run.continuous.GAP=continuous_rgb.GAP=60
    run.continuous.make_feed=continuous_rgb.make_feed
    run.continuous.WATCH=continuous_rgb.WATCH
    run.continuous.summarize=continuous_rgb.summarize
    rows=read(OUT/'frozen/playlist.json')
    if args.quick:
        path=OUT/'frozen/quick-playlist.json'
        if path.exists():rows=read(path)
        else:
            rng=random.Random(20261113)
            historical={r['id']:r for r in read(OUT/'frozen/historical.json')['per_clip']}
            missed=set(protocol['all_prior_misses']);chosen=[]
            for source in ['URFD','GMDCSA24','OmniFall Synthetic']:
                candidates=[r for r in rows if r['source']==source and r['id'] in missed and r['id']!='urfd-fall-14']
                chosen+=rng.sample(candidates,4)
            for source,n in [('URFD',1),('GMDCSA24',1),('OmniFall Synthetic',2)]:
                candidates=[r for r in rows if r['source']==source and r['positive'] and r['id'] not in missed
                            and historical[r['id']]['baseline']['classification']=='TP']
                chosen+=rng.sample(candidates,n)
                controls=[r for r in rows if r['source']==source and not r['positive'] and r['id']!='ofsyn-sit_down-sit_down_el_169']
                chosen+=rng.sample(controls,n)
            assert len(chosen)==len({r['id'] for r in chosen})==20
            save(path,chosen);rows=chosen
            save(OUT/'frozen/quick-protocol.json',{'seed':20261113,'files':20,'previous_misses':12,
                 'known_detections':4,'nonfalls':4,'gap_seconds':60,'selection':'Stratified by dataset; excludes two development smoke clips',
                 'limitation':'Small development screen, not a full regression of all previous misses.'})
    groups=[rows[i:i+5] for i in range(0,len(rows),5)]
    if args.smoke:
        # Exact same small cohort and ordering on fresh main and candidate builds.
        chosen=[next(r for r in rows if r['id']=='urfd-fall-14'),next(r for r in rows if not r['positive'])]
        work=[('main-smoke',0,chosen,'main.tar.gz'),('candidate-smoke',0,chosen,'candidate.tar.gz')]
    else:work=[('candidate-quick' if args.quick else 'candidate',i,g,'candidate.tar.gz') for i,g in enumerate(groups)]
    for arm,index,batch,archive in work:
        folder=OUT/arm/f'batch-{index:03d}';folder.mkdir(parents=True,exist_ok=True)
        if (folder/'report.json').exists():
            cached=read(folder/'report.json')
            if not all(c['preview_verified'] and c['reviews'] and not c.get('safety_errors') for c in cached['clips']):
                raise RuntimeError('Saved batch is invalid; retain evidence and create a new revision')
            continue
        required=(sum(r['seconds'] for r in batch)+60*(len(batch)-1)+92)*30*(640*480*1.5+6)+15e9
        if shutil.disk_usage('/tmp').free<required:raise RuntimeError('Not enough free disk for bounded replay plus reserve')
        save(OUT/'status.json',{'state':'running','pid':os.getpid(),'arm':arm,'batch':index,'updated':time.time()})
        def watch(clip,stage,**data):
            save(OUT/'status.json',{'state':'running','pid':os.getpid(),'arm':arm,'batch':index,
                                  'clip':clip,'stage':stage,'updated':time.time()})
        run.watch=watch;run.ARCHIVE=OUT/'frozen'/archive
        print(arm,index,'files',len(batch),flush=True)
        report=run.runclip(batch[0],folder,sequence=batch,frozen=True)
        # Evidence errors stay unscored. Never turn missing reviews into a quiet pass.
        save(folder/'report.json',report)
        if not all(c['preview_verified'] and c['reviews'] and not c.get('safety_errors') for c in report['clips']):
            raise RuntimeError('Replay preview or review coverage invalid; inspect retained evidence')
        if not args.smoke:print(json.dumps({k:v for k,v in publish(protocol,arm,len(rows)).items() if k not in ['cases','limitations']}),flush=True)
    save(OUT/'status.json',{'state':'smoke-complete' if args.smoke else 'complete','updated':time.time()})

if __name__=='__main__':
    try:main()
    except Exception as exc:
        save(OUT/'status.json',{'state':'interrupted','error':repr(exc),'updated':time.time()})
        raise
