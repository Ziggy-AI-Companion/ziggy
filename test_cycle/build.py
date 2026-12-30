"""Generate the portable, offline daily test ledger."""
import json
from pathlib import Path
from checkpoint import ROOT,snap
d=Path(__file__).parent
falls=json.loads((ROOT/'live_fall_test/clips.json').read_text())[:5];daily=json.loads((ROOT/'live_fall_test/daily-activities.json').read_text())
cases=[]
for f,n in zip(falls,daily):
    for x,pos in [(f,True),(n,False)]:
        cases.append({'id':x['id'],'activity':x.get('activity','Staged fall'),'positive':pos,'duration':round(x['seconds'],1),'sha':x['sha256'],'source':x['source']})
rotation=json.loads((d/'performance-rotation.json').read_text())
nightly=[[{k:r[k] for k in ('id','positive','source','duration','activity','partition')} for r in night] for night in rotation['nights']]
template=(d/'tracker.template').read_text()
(d/'index.html').write_text(template.replace('__SEED__',json.dumps({'day':snap(),'cases':cases,'nights':nightly,'anchor':rotation['anchor']})))

feed=d/'nightly-runs';feed.mkdir(exist_ok=True)
for n,val in [('latest','window.nightlyLive=null;'),('history','window.nightlyRuns=[];')]:
    if not (feed/(n+'.js')).exists():(feed/(n+'.js')).write_text(val)
