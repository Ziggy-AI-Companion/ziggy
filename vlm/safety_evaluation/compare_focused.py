"""Compare the fixed validation subset against its preserved baseline; no inference."""
import json, statistics
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def summarize(rows):
    valid=[r for r in rows if r['status']=='ok']
    pos=[r for r in valid if r['positive']];neg=[r for r in valid if not r['positive']]
    lat=[w['latency_ms']/1000 for r in valid for w in r['windows']]
    return {'runs':len(rows),'errors':len(rows)-len(valid),'positive':len(pos),'negative':len(neg),
            'detected_positive':sum(r['detected'] for r in pos),'false_positive':sum(r['detected'] for r in neg),
            'recall':sum(r['detected'] for r in pos)/len(pos) if pos else None,
            'median_safety_seconds':statistics.median(lat) if lat else None,
            'elapsed_seconds':sum(r['elapsed_seconds'] for r in rows)}

def compare(folder="focused_v2"):
    ids=set(json.loads((ROOT/'focused_selection.json').read_text())['ids'])
    read=lambda path:[json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []
    baseline=read(ROOT/'replay_results.jsonl');new=read(ROOT/folder/'replay_results.jsonl')
    new=list({(r['signature'],r['id'],r['rag']):r for r in new}.values())
    reports=[]
    for signature in sorted({r['signature'] for r in new}):
        for rag in [False,True]:
            results=[r for r in new if r['signature']==signature and r['rag']==rag and r['id'] in ids]
            completed={r['id'] for r in results}
            old=[r for r in baseline if r['rag']==rag and r['id'] in completed]
            previous=read(ROOT/'focused_v2/replay_results.jsonl') if folder!='focused_v2' else []
            previous=[r for r in previous if r['rag']==rag and r['id'] in completed]
            reports.append({'previous_focused_matched':summarize(previous),'signature':signature,'rag':rag,'expected_runs':len(ids),'baseline_matched':summarize(old),'new':summarize(results)})
    output=ROOT/folder/'comparison.json';output.write_text(json.dumps(reports,indent=2))
    print('Matched validation comparison:',output)
    print('This small validation experiment changes multiple components. It is not independent final accuracy, live speech latency, or a causal RAG-only comparison.')
if __name__=='__main__':compare()
