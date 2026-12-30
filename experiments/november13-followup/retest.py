"""Eight-file black-box development screen, with unchanged 60-second neutral gaps."""
import fcntl, importlib.util, json, sys, tarfile, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'experiments/november13-cosmos'))
OUT=Path(__file__).resolve().parent/'results'/'screen-v10'
spec=importlib.util.spec_from_file_location('evaluate',ROOT/'experiments/november13-cosmos/evaluate.py')
e=importlib.util.module_from_spec(spec);spec.loader.exec_module(e)
e.OUT=OUT
original_prepare=e.prepare

def prepare():
    frozen=OUT/'frozen'
    if (frozen/'followup.json').exists():
        return e.read(frozen/'protocol.json')
    protocol=original_prepare()
    prior=ROOT/'experiments/november13-cosmos/results/cosmos-only-v4/frozen/quick-playlist.json'
    ids={'gmd-Subject_2-Fall-20','gmd-Subject_2-Fall-15','ofsyn-fall-fall_yo_194','gmd-Subject_2-Fall-23'}
    rows=[r for r in e.read(prior) if r['id'] in ids or not r['positive']]
    assert len(rows)==8
    e.save(frozen/'quick-playlist.json',rows)
    # Include newly authored runtime files, excluding local data, models and keys.
    paths=sorted(set(protocol['source_hashes'])|{str(p.relative_to(ROOT)) for p in (ROOT/'vlm').iterdir()
                                               if p.suffix in {'.py','.js','.html','.json'} and p.is_file()})
    with tarfile.open(frozen/'candidate.tar.gz','w:gz') as tar:
        for p in paths:tar.add(ROOT/p,arcname=p,recursive=False)
    protocol['source_hashes']={p:e.sha(ROOT/p) for p in paths}
    protocol['archives']['candidate.tar.gz']=e.sha(frozen/'candidate.tar.gz')
    protocol['limits'] += ['Eight selected development cases: four misses and four non-falls. Not held-out accuracy.',
                           'Prior baseline alarms include wrong-scene captions; audit source-frame evidence before crediting recovery.']
    e.save(frozen/'protocol.json',protocol)
    e.save(frozen/'followup.json',{'ids':[r['id'] for r in rows]})
    return protocol

if __name__=='__main__':
    lock=(ROOT/'experiments/november13-continuous/results/gpu.lock').open('a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    e.prepare=prepare
    sys.argv=[sys.argv[0],'--quick']
    e.main()
