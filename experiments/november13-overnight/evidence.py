"""Time-match a visible incident to the reviewed clip instead of scoring an early unrelated alarm."""
import json
from pathlib import Path
import statistics
import math
import re
HERE=Path(__file__).resolve().parent
OUT=HERE/'results'
def read(f):return json.loads(f.read_text())
def percentile(v,q):
    return sorted(v)[max(0,math.ceil(len(v)*q)-1)] if v else None

def audit(stage,pair,source_stage=None):
    data=read(OUT/'protocol.json')
    source=source_stage or stage
    group=(read(OUT/'historical-protocol.json')['clips'] if source=='historical' else data['groups'][source])
    lookup={r['id']:r for r in group}
    onsets=read(HERE/'onsets.json')['events']
    rows=[];peak=[];review=[];age=[];speech=[];unmatched=0
    folder=OUT/stage/'-'.join(pair)
    batches=sorted(folder.glob('batch-[0-9][0-9]/report.json'))
    if (folder/'report.json').is_file():batches.append(folder/'report.json')
    for p in batches:
        r=read(p);unmatched+=len(r['unattributed_incident_ids'])
        metrics=[json.loads(l) for l in (p.parent/'metrics.jsonl').read_text().splitlines() if l.strip()]
        peak.extend(m['peak_memory_gb'] for m in metrics if isinstance(m.get('peak_memory_gb'),(int,float)))
        traces=[json.loads(l)['trace'] for l in (p.parent/'evidence/reviews.jsonl').read_text().splitlines() if l.strip()]
        roles=read(p.parent/'model-roles.json')
        assert {t['vision_model'] for t in traces if 'vision_model' in t}=={roles['vision']}
        for c in r['clips']:
            start,end=c['source_start'],c['source_end']
            if not start or not end:continue
            cl=lookup[c['id']];kind=cl['category'];lo,hi=onsets.get(c['id'],[0,0])
            hits=[];aligned=[];ambiguous=[];alignment=[];detection=None
            incident_by_id={e['id']:e for e in r['incident_events'] if e['event']=='incident'}
            for t in traces:
                stamps=[t['frame_times'][i] for i in t.get('observer_indices',[])]
                if not any(start-.04<=a<=end+.04 for a in stamps):continue
                if t.get('status')!='ok':continue
                review.append(t['total_ms']/1000)
                newest=max(stamps)
                age.append(max(0,t['started_at']+t['total_ms']/1000-newest))
                if t.get('final_action') not in ('soft','alert','check_in'):continue
                ident=t.get('incident_id')
                if ident not in c['new_incidents']:continue
                # A later positive review can confirm that a pre-onset check-in pertains to the fall.
                hits.append(t)
                if not any(start+hi-.04<=a<=end+.04 for a in stamps):
                    if any(start+lo-.04<=a<=end+.04 for a in stamps):ambiguous.append(t)
                    continue
                observation=str(t.get('observation',''))
                facts=t.get('visual_facts') or {}
                if kind=='fall':
                    describes=bool(facts.get('person_down') or facts.get('loss_of_support') or re.search(r'\b(fall\w*|fell|slip\w*|collaps\w*|stumbl\w*|loss of (support|balance)|lying|prone|on the floor|on the ground)\b',observation,re.I))
                elif kind=='fire':describes=bool(re.search(r'\b(fire|flames?|blaze|burn\w*|smoke)\b',observation,re.I))
                elif kind=='smoke':describes=bool(re.search(r'\b(smoke|smoking|fumes?|plume|fire|burn\w*)\b',observation,re.I))
                elif kind=='interaction':describes=bool(re.search(r'\b(fight\w*|altercation|struggl\w*|push\w*|hit\w*|attack\w*|assault\w*|aggress\w*|violent|violence|physical (contact|conflict)|grappl\w*|wrestl\w*|grab\w*)\b',observation,re.I))
                else:describes=False
                event=incident_by_id.get(ident,{})
                hazard=event.get('hazard','')
                # Referencing smoke in the background of an invented fall is not an environmental alert.
                if kind in ('fire','smoke'):
                    describes=describes and (hazard=='environmental hazard' or bool(re.search(r'smoke|fire|flame|burn',hazard,re.I)))
                if kind=='interaction':
                    describes=describes and (hazard=='physical interaction' or bool(re.search(r'fight|assault|violence|aggress',hazard,re.I)))
                alignment.append(dict(text=observation,action=t['final_action'],incident_hazard=hazard,describes=describes,
                                      incident=ident,relative=[round(a-start,3) for a in stamps]))
                if describes:
                    aligned.append(t)
                    e=incident_by_id.get(ident)
                    if not e:continue
                    next_event=min((a['at'] for a in incident_by_id.values() if a['at']>e['at']),default=float('inf'))
                    badge=next((a for a,b in r['preview']['badges'] if e['at']-.1<=a<next_event and b.startswith(('RED','AMBER'))),None)
                    if t.get('disposition')=='incident_created' and badge is not None:
                        val=round(badge-start-(lo+hi)/2,3)
                        if detection is None or val<detection:detection=val
            for loop in r['spoken_loops']:
                if loop['incident_id'] in c['new_incidents'] and loop.get('seconds_reply_to_resolution') is not None:
                    speech.append(loop['seconds_reply_to_resolution'])
            rows.append(dict(id=c['id'],category=kind,signal=bool(c['new_incidents']),count=len(c['new_incidents']),
                             preview=c['preview_verified'],reviews=c['reviews'],errors=c['safety_errors'],
                             aligned=bool(aligned),alignment=alignment,possible_onset=bool(ambiguous),onset_badge_s=detection,
                             start_badge_s=c['seconds_to_signal']))
    falls=[r for r in rows if r['category']=='fall']
    checks=[r for r in rows if r['category']=='ordinary']
    hazards=[r for r in rows if r['category'] not in ('fall','ordinary')]
    onset=[r['onset_badge_s'] for r in falls if r['onset_badge_s'] is not None]
    return dict(pair=list(pair),n=len(rows),falls=len(falls),fall_signals=sum(r['signal'] for r in falls),
                aligned_falls=sum(r['aligned'] for r in falls),hazard_signals=sum(r['signal'] for r in hazards),
                aligned_hazards=sum(r['aligned'] for r in hazards),hazards=len(hazards),controls=len(checks),
                false_checks=sum(r['signal'] for r in checks),missing=sum(not r['reviews'] for r in rows),
                errors=sum(r['errors'] for r in rows),duplicates=sum(max(0,r['count']-1) for r in rows),unassigned=unmatched,
                onset_badge_n=len(onset),median_onset_badge=statistics.median(onset) if onset else None,
                p95_onset_badge=percentile(onset,.95),p95_frame_age=percentile(age,.95),
                median_review=statistics.median(review) if review else None,
                max_mlx_peak_gb=max(peak,default=None),
                median_reassurance_to_clear=statistics.median(speech) if speech else None,clips=rows)
