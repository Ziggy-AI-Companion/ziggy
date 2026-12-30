import importlib.util
from pathlib import Path
import json
SPEC=importlib.util.spec_from_file_location('safety_replay',Path(__file__).parents[1]/'safety_evaluation/replay.py')
replay=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(replay)

def test_manifest_all_sources_and_reference_exclusion():
    rows=replay.samples()
    assert len(rows)==2727 and len({r['source'] for r in rows})==6
    refs=replay.reference_hashes()
    assert sum(r['sha256'] in refs for r in rows)==24
    assert all(replay.partition(r)=='reference_diagnostic' for r in rows if r['sha256'] in refs)

def test_real_sample_causal_bounds():
    row=next(r for r in replay.samples() if r['source']=='URFD')
    info=replay.media_info(row)
    for end,images,times in replay.windows(row,info):
        assert len(images)==len(times)<=8
        assert max(times)<=end+1e-6
        assert min(times)>=max(0,end-12)-1/info['fps']

def test_report_separates_errors_and_reference_cases(tmp_path,monkeypatch):
    monkeypatch.setattr(replay,'OUT',tmp_path)
    base=dict(signature='test',source='URFD',rag=True,kind='video',duration=2,windows=[dict(latency_ms=20)])
    rows=[dict(base,id='1',partition='heldout',status='ok',positive=True,detected=True,red_alert=False),
          dict(base,id='2',partition='heldout',status='error',positive=False),
          dict(base,id='3',partition='reference_diagnostic',status='ok',positive=True,detected=True,red_alert=True)]
    (tmp_path/'replay_results.jsonl').write_text('\n'.join(json.dumps(r) for r in rows))
    replay.summarize();summary=json.loads((tmp_path/'summary.json').read_text())
    assert len(summary)==2
    held=next(r for r in summary if r['partition']=='heldout')
    assert held['errors']==1 and held['negative']==0 and held['red_alert_recall']==0
    assert held['coverage']==.5 and held['accuracy_all_cases']==.5


def test_focused_selection_and_dense_short_video():
    path=Path(__file__).parents[1]/'safety_evaluation/replay_v2.py'
    spec=importlib.util.spec_from_file_location('focused_sampling',path)
    runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
    ids=set(json.loads((path.parent/'focused_selection.json').read_text())['ids'])
    selected=[r for r in runner.samples() if r['id'] in ids]
    assert len(selected)==47 and all(runner.partition(r)=='validation' for r in selected)
    assert len({r['source'] for r in selected})==6
    row=next(r for r in selected if r['source']=='Bus Violence')
    info=runner.media_info(row)
    for end,images,times in runner.windows(row,info):
        assert len(images)==8 and len(set(times))==8 and max(times)<=end
