"""Reuse the same 20-file development screen; compare with the pre-fix local build."""
import fcntl,importlib.util,json,shutil,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'experiments/november13-cosmos'))
spec=importlib.util.spec_from_file_location('nov13_evaluate',ROOT/'experiments/november13-cosmos/evaluate.py')
evaluate=importlib.util.module_from_spec(spec);spec.loader.exec_module(evaluate)
evaluate.OUT=HERE/'results'/'regression-v9'
previous=ROOT/'experiments/november13-cosmos/results/cosmos-only-v4'
frozen=evaluate.OUT/'frozen';frozen.mkdir(parents=True,exist_ok=True)
for name in ['quick-playlist.json','quick-protocol.json']:
    if not (frozen/name).exists():shutil.copyfile(previous/'frozen'/name,frozen/name)
if __name__=='__main__':
    lock=(HERE/'results/gpu.lock').open('a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    expected=json.loads((HERE/'results/candidate-v9-sources.json').read_text())
    import hashlib
    assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in expected.items()), 'Candidate changed after continuous freeze'
    sys.argv=[sys.argv[0],'--quick'];evaluate.main()
    old={r['id']:r for r in json.loads((previous/'comparison.json').read_text())['cases']}
    now=json.loads((evaluate.OUT/'comparison.json').read_text())
    assert set(old)=={r['id'] for r in now['cases']}
    result={'completed':now['completed'],'counts':now['counts'],
            'previous_counts':json.loads((previous/'comparison.json').read_text())['counts'],
            'lost_detections':[r['id'] for r in now['cases'] if old[r['id']]['classification']=='TP' and r['classification']!='TP'],
            'recovered_falls':[r['id'] for r in now['cases'] if old[r['id']]['classification']=='FN' and r['classification']=='TP'],
            'cases':[{'id':r['id'],'before':old[r['id']]['classification'],'after':r['classification']} for r in now['cases']]}
    (evaluate.OUT/'paired-v4.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='cases'}),flush=True)
