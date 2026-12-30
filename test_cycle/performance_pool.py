"""Build a reproducible seven-night rotation from local fall-detection video manifests."""
import json, hashlib, itertools
from collections import defaultdict
from pathlib import Path
from checkpoint import ROOT
def build_pool():
    base=ROOT/'vlm/safety_benchmark'
    data={r['id']:r for name in ['pilot','expanded_candidates'] for r in json.loads((base/f'manifests/{name}.json').read_text())}
    inv={r['id']:r for r in json.loads((ROOT/'vlm/safety_evaluation/inventory.json').read_text())['samples']}
    groups=defaultdict(list);seen=set()
    for k,r in sorted(data.items()):
        if r['target']!='fall' or r['source'] not in ('URFD','GMDCSA24','OmniFall Synthetic'):continue
        path=base/r['path'];m=inv[k]
        if m['kind']!='video' or m.get('error') or not path.is_file():raise ValueError(k)
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if digest!=r['sha256']:raise ValueError('Local video differs: '+k)
        if digest in seen:continue
        seen.add(digest);positive=r['positive']
        groups[r['source'],positive].append(dict(id=k,source=r['source'],positive=positive,path=r['path'],sha256=digest,partition=m['partition'],duration=m['duration'],frames=m['frames'],fps=m['fps'],activity=('Fall' if positive else 'Non-fall activity')+' · '+r['source']))
    nights=[[] for _ in range(7)];offset=0
    for group,rows in sorted(groups.items()):
        rows.sort(key=lambda r:hashlib.sha256(('guardian-perf-v1:'+r['id']).encode()).digest())
        for i,r in enumerate(rows):nights[(i+offset)%7].append(r)
        offset=(offset+len(rows))%7
    for j,rows in enumerate(nights):
        clusters=defaultdict(list)
        for r in rows:clusters[r['positive']].append(r)
        for rs in clusters.values():rs.sort(key=lambda r:hashlib.sha256((str(j)+r['id']).encode()).digest())
        rows[:]=[r for pair in itertools.zip_longest(clusters[True],clusters[False]) for r in pair if r]
    return nights
if __name__=='__main__':
    p=Path(__file__).with_name('performance-rotation.json')
    p.write_text(json.dumps({'version':2,'anchor':'2026-11-09','nights':build_pool()},indent=1)+'\n')
