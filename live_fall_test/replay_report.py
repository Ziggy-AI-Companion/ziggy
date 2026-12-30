"""Build local evidence galleries and comparable clip-level scorecards."""
import csv, html, json, os, statistics, sys
from pathlib import Path
esc=lambda s:html.escape(str(s),quote=True)
def stat(values):
    a=sorted(v for v in values if v is not None)
    return {'n':len(a),'median_s':round(statistics.median(a),3) if a else None,'max_s':round(max(a),3) if a else None}
def classify(c,suite):
    continuous='preview_verified' in c
    valid=c['preview_verified'] if continuous else c.get('status')=='ok'
    signal=bool(c.get('new_incidents')) if continuous else bool(c.get('check_in_shown') or c.get('red_shown'))
    if not valid:return 'unscored'
    if suite=='floor-scenario' and c.get('expected')=='quiet':suite='daily'
    if suite=='floor-scenario' and c.get('expected') in ('amber','amber_or_red'):suite='falls'
    if suite=='falls':return 'TP' if signal else 'FN'  # no review on a verified feed is an end-to-end miss
    if signal:return 'FP'
    reviewed=c.get('reviews',c.get('overlapping_reviews',0))
    return 'TN' if reviewed and not c.get('safety_errors') and not c.get('incident_without_signal') else 'unscored'
def publish(run,report):
    suite=report.get('suite','falls'); counts={k:0 for k in ('TP','FN','FP','TN','unscored')}
    traces=[];latencies=[];voice=[];stage_ms={'vision_ms':[],'reasoning_ms':[]}
    for p in sorted(run.rglob('reviews.jsonl')):
        for line in p.read_text().splitlines():
            row=json.loads(line);traces.append((p.parent,row))
            for k in stage_ms:
                if k in row['trace']:stage_ms[k].append(row['trace'][k]/1000)
    gallery=[];tested=[]
    for c in report['clips']:
        result=classify(c,suite);counts[result]+=1
        dt=c.get('seconds_to_signal',c.get('seconds_to_visible_signal'))
        if result in ('TP','FP') and dt is not None:latencies.append(dt)
        a=c.get('source_start',(c.get('preview') or {}).get('first')); b=c.get('source_end',(c.get('preview') or {}).get('end'))
        events=report.get('incident_events',c.get('incident_events',[]));ids=set(c.get('new_incidents',[]))
        if not ids and result in ('TP','FP') and a and b:
            ids={e['id'] for e in events if e['event']=='incident' and e['start']<=b and e['end']>=a}
        finished=[e['at']-a for e in events if e['event']=='checkin_delivered' and e['id'] in ids and a and e['at']>=a]
        if finished:voice.append(min(finished))
        gallery.append('<h2>'+esc(c['id'])+' · '+result+'</h2>')
        matched=0; seen=0
        for base,row in traces:
            if base.parent!=run and base.parent.name!=c['id']:continue
            samples=row['samples']
            if not a or not b or not samples or samples[0]['at']>b or samples[-1]['at']<a:continue
            matched+=1;t=row['trace'];inside=sum(a<=s['at']<=b for s in samples);seen+=inside
            gallery.append(f'<h3>Review {matched} · {inside}/{len(samples)} sampled frames inside clip</h3><div class="frames">')
            for idx,s in enumerate(samples):
                rel=os.path.relpath(base/s['jpeg'],run); tag='clip' if a<=s['at']<=b else 'outside'
                if idx not in t.get('observer_indices',range(len(samples))):tag+=' · excluded: uniform'
                gallery.append(f'<a href="{esc(rel)}"><img loading="lazy" src="{esc(rel)}"><br>{s["at"]-a:+.2f}s · {tag}</a>')
            gallery.append('</div><p><b>Cosmos:</b> '+esc(t.get('observation','No observation recorded'))+'</p><p><b>Qwen:</b> '+esc(t.get('raw_decision','No decision recorded'))+'</p><p><b>Controller:</b> '+esc(t.get('disposition',t.get('status')))+'</p><details><summary>Reasoner inputs, retries, timings and errors</summary><pre>'+esc(json.dumps(t,indent=2,ensure_ascii=False))+'</pre></details>')
        if not matched:gallery.append('<p>No overlapping frame trace available. Do not infer what the model saw.</p>')
        tested.append(dict(clip=c['id'],classification=result,seconds_to_signal=dt,seconds_to_completed_checkin=min(finished) if finished else None,overlapping_traces=matched,in_clip_frame_appearances=seen))
    metric_rows=[json.loads(line) for path in run.rglob('metrics.jsonl') for line in path.read_text().splitlines()]
    completed=sum(m['kind']=='safety_review' for m in metric_rows)
    successful_traces=sum(r['trace'].get('status')=='ok' for _,r in traces)
    tp,fn,fp,tn=[counts[k] for k in ('TP','FN','FP','TN')]
    fraction=lambda n,d:round(n/d,4) if d else None
    prof=run/'protocol.json';protocol=json.loads(prof.read_text()) if prof.exists() else {}
    summary=dict(suite=suite,gap_seconds=report.get("gap_seconds",protocol.get("gap_seconds")),planned=len(protocol.get('clips',tested)),attempted=len(tested),counts=counts,
                 accuracy_on_scored=fraction(tp+tn,tp+tn+fp+fn),fall_recall=fraction(tp,tp+fn),nonfall_signal_rate=fraction(fp,tn+fp),
                 clip_start_to_visible_signal=stat(latencies),clip_start_to_completed_checkin=stat(voice),
                 review_stages={k[:-3]:stat(vs) for k,vs in stage_ms.items()},traced_reviews=len(traces),successful_review_metrics=completed,successful_traces=successful_traces,clips=tested)
    if suite=='floor-scenario':
        # These are intervention expectations, NOT medical fall labels.
        summary['metric_target']='expected intervention (not dataset fall accuracy)'
        summary['policy_outcomes']=[{k:c.get(k) for k in ('id','expected','outcome','policy_match')} for c in report['clips']]
        matched=[c['policy_match'] for c in report['clips'] if c['policy_match'] is not None]
        summary['exact_action_accuracy']=sum(matched)/len(matched) if matched else None
        summary['expected_signal_recall']=summary.pop('fall_recall');summary['fall_recall']=None
        summary['quiet_control_interruption_rate']=summary.pop('nonfall_signal_rate');summary['nonfall_signal_rate']=None
    report['scorecard']=summary;(run/'scorecard.json').write_text(json.dumps(summary,indent=2))
    (run/'review-gallery.html').write_text('<!doctype html><meta charset=utf-8><title>Safety review evidence</title><style>body{font:16px system-ui;max-width:1100px;margin:2em auto}.frames{display:flex;overflow:auto;gap:8px}.frames img{width:145px}pre{white-space:pre-wrap}h2{border-top:1px solid #aaa;padding-top:1em}</style><h1>Safety review evidence</h1><p>Times relative to clip start, not fall onset. An amber or red signal counts as positive. A non-fall signal can still be a reasonable precaution. Misses have no response latency.</p><pre>'+esc(json.dumps({k:v for k,v in summary.items() if k!='clips'},indent=2))+'</pre>'+''.join(gallery))
    history=[]
    for p in sorted(run.parent.glob('*/scorecard.json')):
        d=json.loads(p.read_text());history.append({'run':p.parent.name,'suite':d['suite'],'gap_seconds':d.get('gap_seconds'),'attempted':d['attempted'],**d['counts'],'accuracy_on_scored':d['accuracy_on_scored'],'fall_recall':d['fall_recall'],'nonfall_signal_rate':d['nonfall_signal_rate'],'signal_latency_n':d['clip_start_to_visible_signal']['n'],'median_signal_seconds':d['clip_start_to_visible_signal']['median_s']})
    with (run.parent/'score-history.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(history[0]));w.writeheader();w.writerows(history)
    print('Scorecard:',run/'scorecard.json','Evidence:',run/'review-gallery.html')
if __name__=='__main__':
    run=Path(sys.argv[1]);publish(run,json.loads((run/'report.json').read_text()))
