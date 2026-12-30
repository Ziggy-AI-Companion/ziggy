"""Portable incremental results: append journal, atomic snapshots, static-site feed."""
import json, os, time, statistics
from pathlib import Path
from datetime import datetime
from collections import Counter
from caption_grade import grade

def atomic(path,text):
    tmp=path.with_suffix('.tmp');tmp.write_text(text);os.replace(tmp,path)
def write_js(path,var,obj):atomic(path,'window.'+var+'='+json.dumps(obj,ensure_ascii=True)+';')
def distribution(values):
    xs=sorted(x for x in values if x is not None)
    import math
    return dict(n=len(xs),median=statistics.median(xs) if xs else None,p95=xs[math.ceil(.95*len(xs))-1] if xs else None,max=xs[-1] if xs else None)
def evaluate(label,clip,events,loops):
    ids=set(clip['new_incidents'])
    opened=[i for i in events if i.get('event')=='incident' and i['id'] in ids]
    heard=[e for e in events if e.get('event')=='checkin_delivered' and e['id'] in ids]
    replies=[e for e in events if e.get('event')=='response' and e.get('source')=='spoken' and e['id'] in ids]
    verified=clip['preview_verified']
    triggered=bool(ids)
    closed=bool(ids) and all(any(l['incident_id']==i and l['passed'] for l in loops) and any(h['id']==i for h in heard) for i in ids)
    known_quiet=clip['reviews'] and not clip.get('incident_without_signal') and not clip['safety_errors']
    label_score=('TP' if triggered else 'FN') if label else ('FP' if triggered else 'TN' if known_quiet else 'unscored')
    if not verified:label_score='unscored'
    workflow=None if label_score=='unscored' else (len(ids)==1 and closed if label else not triggered)
    stage=('preview not verified' if not verified else
           'unexpected interruption' if not label and triggered else
           'no overlapping review' if not clip['reviews'] else
           'review error' if clip.get('safety_errors') else
           'incident not shown' if clip.get('incident_without_signal') else
           'no visible alert' if label and not triggered else
           'duplicate incidents' if len(ids)>1 else
           'question not delivered' if triggered and not all(any(e['id']==i for e in heard) for i in ids) else
           'spoken confirmation not verified' if triggered and not closed else 'none')
    return dict(failure_stage=stage,classification=label_score,app_pass=workflow,outcome=clip['outcome'],coverage=clip['reviews'],incident_ids=sorted(ids),questions=[e.get('announcement') for e in opened],delivered=bool(heard),confirmed=closed,
        transcript=[r.get('transcript') for r in replies],signal_s=clip.get('seconds_to_signal'),
        speech_s=round(min(e['at'] for e in heard)-clip['source_start'],2) if heard else None,
        reply_s=next((l['seconds_reply_to_resolution'] for l in loops if l['incident_id'] in ids and l['passed']),None))
class Progress:
    def __init__(self,folder,day,night,checkpoint,rows,existing=None,series=None):
        self.folder=folder; self.dir=existing or folder/('run-'+time.strftime('%Y%m%d-%H%M%S')+f'-n{night}-'+str(time.time_ns()));self.dir.mkdir(parents=True,exist_ok=True)
        self.trace_pos=0;self.captions=[];self.rows=rows;self.series=series
        if existing:
            self.data=json.loads((existing/'progress.json').read_text())
            if self.data['checkpoint']['checksum']!=checkpoint['checksum'] or [r['id'] for r in self.data['playlist']]!=[r['id'] for r in rows]:
                raise ValueError('Checkpoint or playlist differs from interrupted run.')
            kept={k:v for k,v in self.data['cases'].items() if v.get('finalized')}
            self.data.update(cases=kept,state='preparing',reason=None,eta_at=None,current='Restoring saved results')
        else:
            self.data=dict(run=self.dir.name,date=day,night=night,checkpoint=checkpoint,planned=len(rows),started=time.time(),state='preparing',completed=0,cases={},playlist=[{'id':r['id'],'positive':r['positive'],'source':r['source']} for r in rows])
        self.rows=[r for r in rows if r['id'] not in self.data['cases']]
        self.attempt=len(self.data.setdefault('sessions',[]))+1
        self.artifacts=self.dir/('session-'+str(self.attempt)) if series else self.dir
        self.artifacts.mkdir(exist_ok=True)
        self.data.setdefault('played_ids',[])
        self.data['sessions'].append(dict(number=self.attempt,started=time.time(),pending=len(self.rows),fresh_app=True))
        self.flush()
    def flush(self):
        d=self.data;d['updated']=time.time();cases=d['cases'];d['completed']=len(cases)
        d['stats']={k:distribution([r[k] for r in cases.values()]) for k in ('signal_s','speech_s','reply_s')}
        d['counts']=dict(Counter(r['classification'] for r in cases.values()))
        counts={'passed':0,'failed':0,'unscored':0,'provisional':0}
        for c in cases.values():
            key='provisional' if not c.get('finalized') else 'passed' if c['app_pass'] is True else 'failed' if c['app_pass'] is False else 'unscored'
            counts[key]+=1
        d['workflow_counts']=counts
        if self.series:
            prior=self.series['finished']
            d['rotation']={'id':self.series['id'],'total':self.series['planned'],'prior_rows':[r for x in prior.values() for r in x.get('rollup',[])],'prior_played':sum(x.get('played',0) for x in prior.values()),'counts':{k:v+sum(x['counts'][k] for x in prior.values()) for k,v in counts.items()}}
        text=json.dumps(d,ensure_ascii=True);atomic(self.dir/'progress.json',text);write_js(self.dir/'progress.js','nightlyLive',d)
        write_js(self.folder/'latest.js','nightlyLive',d)
        write_js(self.folder/'history.js','nightlyRuns',sorted((p.name for p in self.folder.glob('run-*') if (p/'progress.json').exists()),reverse=True))
    def update(self,report,n,finalized,label,eta):
        d=self.data;d.update(state='running',current=label,eta_at=eta)
        trace=self.artifacts/'evidence/reviews.jsonl'
        if trace.exists():
            with trace.open() as f:
                f.seek(self.trace_pos)
                while True:
                    line=f.readline()
                    if not line.endswith('\n'):break
                    record=json.loads(line);self.trace_pos=f.tell();t=record['trace']
                    ts=[record['samples'][i]['at'] for i in t.get('observer_indices',range(len(record['samples'])))]
                    if ts:self.captions.append((ts,t.get('observation',''),t.get('final_action')))
        for clip,r in zip(report['clips'][:finalized],self.rows):
            info=dict(id=r['id'],source=r['source'],positive=r['positive'],**evaluate(r['positive'],clip,report['incident_events'],report['spoken_loops']))
            a,b=clip['source_start'],clip['source_end']
            matched=[(txt,act) for ts,txt,act in self.captions if a and b and any(a<=t<=b for t in ts)]
            info['observer_captions']=[txt for txt,_ in matched]
            info['auto_observer_grade']=grade(info['observer_captions'])
            info['review_actions']=[act for _,act in matched]
            if not info['incident_ids'] and info['outcome']=='no new signal' and any(act=='view_uncertain' for _,act in matched):info['outcome']='view uncertain · no signal'
            if not r['positive'] and not info['incident_ids'] and not matched:
                info.update(classification='unscored',app_pass=None,failure_stage='no attributed observer evidence')
            active_ids=info['incident_ids']
            # A reported row can still receive a late check-in or ASR response.
            # Resume only across completed attribution windows; unresolved rows replay.
            info['finalized']=(label=='Finished playback' or (n>self.rows.index(r)+1 and (not active_ids or info['confirmed'])))
            info['session']=self.attempt
            if info!=d['cases'].get(r['id']):
                with (self.dir/'cases.jsonl').open('a') as f:f.write(json.dumps(dict(time=time.time(),**info))+'\n')
                d['cases'][r['id']]=info
        self.flush()
    def played(self,ids):
        self.data['played_ids']=sorted(set(self.data['played_ids']).union(ids))
    def pulse(self,label,eta):
        self.data.update(current=label,eta_at=eta);self.flush()
    def finish(self,state,reason=None):
        self.data.update(state=state,reason=reason,eta_at=None);self.flush()
