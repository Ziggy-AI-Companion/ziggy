"""Report source-aligned decisions separately from actual new check-in incidents."""
import json,math,statistics
from pathlib import Path

OUT=Path(__file__).resolve().parent/'results'
POSITIVE={'soft','check_in','alert'}
def read(p):return json.loads(p.read_text())
def stats(values):
    values=sorted(values)
    return {'n':len(values),'median':round(statistics.median(values),3) if values else None,
            'p95':round(values[math.ceil(.95*len(values))-1],3) if values else None,
            'max':round(max(values),3) if values else None}

def summarize(arm):
    p=OUT/arm;report=read(p/'report.json');protocol=read(p/'protocol.json')
    segment=report['preview']['segments'][0];zero=segment['first'];end=segment['end']
    traces=[json.loads(l)['trace'] for l in (p/'evidence/reviews.jsonl').read_text().splitlines()]
    real=[t for t in traces if t.get('observer_indices')]
    good=[t for t in real if t['status']=='ok']
    def times(t):return [t['frame_times'][i] for i in t['observer_indices']]
    def finished(t):return t['started_at']+t.get('total_ms',0)/1000
    live=[t for t in good if zero<=finished(t)<=end]
    inc=[e for e in report['incident_events'] if e['event']=='incident']
    events=[];assigned=set()
    for e in protocol['events']:
        a,b=zero+e['onset'],zero+e['end']
        seen=[t for t in good if sum(a<=x<=b for x in times(t))>=2]
        flags=[t for t in seen if t.get('final_action') in POSITIVE]
        emitted=[i for i in inc if i['start']<=b and i['end']>=a]
        assigned.update(i['id'] for i in emitted)
        events.append({**e,'reviews':len(seen),'flagged':bool(flags),
                       'first_positive_seconds_from_onset':round(finished(flags[0])-a,3) if flags else None,
                       'first_checkin_seconds_from_onset':round(min(i['at'] for i in emitted)-a,3) if emitted else None,
                       'new_incidents':len(emitted),
                       'evidence':[{'action':t.get('final_action'),'description':t.get('observation'),
                                    'disposition':t.get('disposition'),'association':t.get('association')} for t in flags]})
    lag=[{'seconds':round(finished(t)-zero,3),'age':round(finished(t)-max(times(t)),3)} for t in live]
    sampled=sorted({t for review in good for t in times(review) if zero<=t<=end})
    result={'arm':arm,'preview_verified':report['clips'][0]['preview_verified'],
        'source_falls':1,'repetitions':len(events),'fall_phases_flagged':sum(e['flagged'] for e in events),
        'fall_phases_with_new_checkin':sum(bool(e['new_incidents']) for e in events),
        'incidents':len(inc),'off_event_incidents':sum(i['id'] not in assigned for i in inc),
        'duplicate_incidents_during_same_fall':sum(max(0,e['new_incidents']-1) for e in events),
        'review_errors':sum(t['status']=='error' for t in traces),
        'live_review_age_seconds':stats([r['age'] for r in lag]),
        'last_live_review_age_seconds':lag[-1]['age'] if lag else None,
        'total_review_seconds':stats([t['total_ms']/1000 for t in good]),
        'spoken_loops_passed':sum(x['passed'] for x in report['spoken_loops']),
        'spoken_loops':len(report['spoken_loops']),
        'suppressed_continuations':sum(t.get('disposition')=='acknowledged_continuing_activity' for t in good),
        'unique_source_samples':len(sampled),
        'source_tail_after_last_reviewed_frame_seconds':round(end-sampled[-1],3) if sampled else round(end-zero,3),
        'sample_gap_seconds':stats([b-a for a,b in zip(sampled,sampled[1:])]),
        'effective_sample_hz':round((len(sampled)-1)/(sampled[-1]-sampled[0]),3) if len(sampled)>1 else None,
        'fall_events':events,'lag':lag,'limits':protocol['limits']+[
            'A flagged fall phase requires a positive decision on at least two samples within its annotated descent/down interval. It is distinct from a new audible check-in.',
            'Off-event episodes are questions from evidence outside the annotated fall phases; synthetic cuts may affect them.',
            'The same fixed drain window applies to both builds. Unreviewed source footage at shutdown is an end-to-end coverage failure, not necessarily a model classification error.']}
    (p/'summary.json').write_text(json.dumps(result,indent=2))
    return result

if __name__=='__main__':
    for p in OUT.glob('*/report.json'):
        s=summarize(p.parent.name);print(json.dumps({k:v for k,v in s.items() if k not in ['fall_events','lag','limits']},indent=2))
