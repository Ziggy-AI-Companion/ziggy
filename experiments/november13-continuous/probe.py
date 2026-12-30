"""Prompt-only diagnostic on identical saved image bundles; not a black-box score."""
import ast,fcntl,json,os,subprocess,sys,time
from pathlib import Path
from PIL import Image
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent/'results'
sys.path.insert(0,str(ROOT/'vlm'))
import cosmos_safety
from model_runtime import load_profile,ModelProfile,role_engine,stream_tokens

def policy():
    source=subprocess.check_output(['git','show','3696d34:vlm/cosmos_safety.py'],cwd=ROOT,text=True)
    original=next(ast.literal_eval(n.value) for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='POLICY' for t in n.targets))
    original=original.replace('Return ONLY JSON in this order:', 'A facial expression alone is not evidence of a safety event.\nSet new_event=false ONLY for the same acknowledged activity with no new hazardous\ntransition. Use true for a new descent, another person, worsening danger or uncertainty.\nReturn ONLY JSON in this order:')
    original=original.replace('(same/distinct/unknown), action.', '(same/distinct/unknown), new_event (boolean), action.')
    return original.replace('"relation":"unknown", "action":"monitor"', '"relation":"unknown", "new_event":true, "action":"monitor"')

def main():
    lock=(OUT/'gpu.lock').open('a+');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    dest=OUT/'prompt-probe';dest.mkdir(exist_ok=True)
    assert not (dest/'summary.json').exists(),'Retain the prior diagnostic; choose a new revision'
    text=policy();(dest/'policy.txt').write_text(text)
    os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',DO_NOT_TRACK='1')
    old={r['id']:r for r in json.loads((ROOT/'experiments/november13-cosmos/results/cosmos-only-v4/comparison.json').read_text())['cases']}
    source=OUT/'regression-v9';now=json.loads((source/'comparison.json').read_text());assert now['completed']==20
    cases=[c for c in now['cases'] if old[c['id']]['classification']=='TP' and c['classification']!='TP']
    engine=role_engine(load_profile(ModelProfile('single','cosmos','cosmos')),'vision');results=[]
    for c in cases:
        a,z=c['result']['source_start'],c['result']['source_end'];decisions=[]
        for p in source.rglob('reviews.jsonl'):
            report=json.loads((p.parent.parent/'report.json').read_text());events=report['incident_events']
            for line in p.read_text().splitlines():
                r=json.loads(line);trace=r['trace'];ts=trace.get('frame_times',[]);indices=trace.get('observer_indices',[])
                if not ts or not indices or ts[-1]<a or ts[0]>z:continue
                samples=[r['samples'][i] for i in indices]
                response=next((e for e in reversed(events) if e['event']=='response' and e.get('outcome')=='okay' and e['at']<=trace['started_at']),None)
                incident=None
                if response:
                    incident=next((dict(e) for e in events if e['event']=='incident' and e['id']==response['id']),None)
                    if incident:incident.update(state='resolved',resolved_at=response['at'])
                messages=cosmos_safety.messages([s['at'] for s in samples],incident,response);messages[0]['content']=text
                images=[Image.open(p.parent/s['jpeg']).convert('RGB') for s in samples]
                start=time.perf_counter();raw=''.join(x.text for x in stream_tokens(engine,messages,images,256))
                try:action=cosmos_safety.parse(raw).action
                except Exception:action='invalid'
                item={'before_action':trace['final_action'],'probe_action':action,'seconds':round(time.perf_counter()-start,3),'raw':raw,'frames':[s['sha256'] for s in samples]};decisions.append(item)
                print(c['id'],trace['final_action'],'->',action,flush=True)
        results.append({'id':c['id'],'positive':any(d['probe_action'] in {'soft','check_in','alert'} for d in decisions),'decisions':decisions})
    data={'kind':'prompt-only diagnostic on identical saved image bundles; not end-to-end accuracy','cases':results,'positive_cases':sum(r['positive'] for r in results),'total':len(results)}
    (dest/'summary.json').write_text(json.dumps(data,indent=2));print(json.dumps({k:v for k,v in data.items() if k!='cases'}),flush=True)
if __name__=='__main__':main()
