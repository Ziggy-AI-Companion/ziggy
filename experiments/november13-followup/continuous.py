"""Run the existing continuous-room protocol against this frozen local candidate."""
import fcntl, importlib.util, json, sys, tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('continuous_experiment',ROOT/'experiments/november13-continuous/replay.py')
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
runner.OUT=Path(__file__).resolve().parent/'results'
if __name__=='__main__':
    shared=(ROOT/'experiments/november13-continuous/results/gpu.lock').open('a+')
    fcntl.flock(shared,fcntl.LOCK_EX|fcntl.LOCK_NB)
    label=sys.argv[1] if len(sys.argv)>1 else 'continuous-v10'
    archive=runner.OUT/(label+'.tar.gz');assert not archive.exists()
    protocol=json.loads((runner.OUT/'screen-v10/frozen/protocol.json').read_text())
    files=list(protocol['source_hashes'])
    with tarfile.open(archive,'w:gz') as tar:
        for p in files:tar.add(ROOT/p,arcname=p,recursive=False)
    runner.save(runner.OUT/(label+'-sources.json'),{p:runner.digest(ROOT/p) for p in files})
    sys.argv=[sys.argv[0],label];runner.main()
    spec=importlib.util.spec_from_file_location('summary',ROOT/'experiments/november13-continuous/summarize.py')
    report=importlib.util.module_from_spec(spec);spec.loader.exec_module(report);report.OUT=runner.OUT
    result=report.summarize(label)
    print(json.dumps({k:v for k,v in result.items() if k not in ['fall_events','lag','limits']}),flush=True)
