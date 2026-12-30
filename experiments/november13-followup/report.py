"""Audited development comparison: distinguish alarms from fall-aligned evidence."""
import html,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent/'results'
def read(p):return json.loads(p.read_text())

def main():
    current=read(OUT/'screen-v10/comparison.json')
    prior={c['id']:c for c in read(ROOT/'experiments/november13-continuous/results/regression-v9/comparison.json')['cases']}
    # Approximate onset intervals manually inspected in the saved camera frames.
    # They are not dataset-provided ground truth annotations.
    onset={'gmd-Subject_2-Fall-20':7.9,'gmd-Subject_2-Fall-15':7.9,
           'ofsyn-fall-fall_yo_194':2.3,'gmd-Subject_2-Fall-23':3.9}
    cases=[]
    for c in current['cases']:
        a,z=c['result']['source_start'],c['result']['source_end'];matches=[]
        if c['id'] in onset:
            for p in (OUT/'screen-v10').rglob('reviews.jsonl'):
                for line in p.read_text().splitlines():
                    t=json.loads(line)['trace'];ts=[t['frame_times'][i] for i in t.get('observer_indices',[])]
                    if not ts or not a<=ts[-1]<=z:continue
                    if ts[-1]>=a+onset[c['id']] and t.get('final_action') in {'soft','check_in','alert'}:
                        matches.append({'frames_relative_to_start':[round(v-a,3) for v in ts],
                                        'action':t['final_action'],'facts':t.get('visual_facts'),
                                        'evidence':t.get('observation'),'disposition':t.get('disposition')})
        cases.append({'id':c['id'],'before':prior[c['id']]['classification'],'after':c['classification'],
                      'fall_aligned_positive_reviews':matches,'approximate_onset':onset.get(c['id']),
                      'clip_start_to_first_signal_seconds':c['candidate_signal_seconds'],
                      'early_signal':bool(c['id'] in onset and c['candidate_signal_seconds'] is not None and c['candidate_signal_seconds']<onset[c['id']])})
    data={'screen_cases':cases,'raw_counts':current['counts'],'continuous':{},
          'limitations':['Eight selected development cases, not held-out population accuracy.',
                         'All four falls have positive reviews after the approximate visible descent, but some first alarms occur before it.',
                         'Old v4 local-baseline scores contain wrong-scene captions and must not be treated as audited recall.',
                         'The eight-file screen used a ten-frame cap, with at most eight actual usable frames per call. The later throughput check raises only the maximum pending batch to twelve.',
                         'Continuous test repeats one recorded staged fall six times; replies use prerecorded audio.',
                         'Reviewed-frame age and incident timing are not acoustic microphone-to-speaker latency.']}
    for label,path in [('prior',ROOT/'experiments/november13-continuous/results/candidate-v9/summary.json'),
                       ('facts-ten',OUT/'continuous-v10/summary.json'),('facts-twelve',OUT/'continuous-v12/summary.json')]:
        if path.exists():data['continuous'][label]=read(path)
    if (OUT/'continuous-v11/summary.json').exists():
        data['rejected_syntax_trial']=read(OUT/'continuous-v11/summary.json')
        data['limitations'].append('The first twelve-frame trial stalled on capitalized True/False output and is rejected (19 parse errors). The final trial normalizes only bare boolean casing; actions remain strictly validated.')
    (OUT/'comparison.json').write_text(json.dumps(data,indent=2))
    rows=''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in [c['id'],c['before'],c['after'],len(c['fall_aligned_positive_reviews']) or '—'])+'</tr>' for c in cases)
    continuous=''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in [label,d['fall_phases_with_new_checkin'],d['off_event_incidents'],d['duplicate_incidents_during_same_fall'],d['live_review_age_seconds']['median'],d['last_live_review_age_seconds'],f"{d['spoken_loops_passed']}/{d['spoken_loops']}"])+'</tr>' for label,d in data['continuous'].items())
    page='''<!doctype html><meta charset="utf-8"><title>November 13 follow-up</title><style>body{font:16px/1.6 system-ui;background:#f4f5f2;color:#23372b;max-width:1100px;margin:36px auto;padding:24px}h1{line-height:1.2}section{background:white;border:1px solid #dce1db;padding:24px;border-radius:16px;margin:20px 0}table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;border-bottom:1px solid #ddd;padding:10px}.scroll{overflow:auto}.status{color:#885200;font-weight:bold}li{margin:8px 0}</style>
<h1>November 13 · local experiment</h1><p class="status">Four fall clips triggered; false alarms increased. Not ready for a main-branch merge.</p>
<section><h2>What caused the misses</h2><p>Saved samples contained the falls. Cosmos described floor-down posture but chose monitor. Explicit visual facts now establish a minimum check-in, without another model pass. Three of four non-fall controls also triggered, so these changes do not establish improved overall accuracy.</p>
<p>The older local v4 baseline credited wrong-scene captions as detections. Below, “before” means the immediately preceding v9 build, not main or the nightly baseline. TP/FP describe an alarm somewhere in the clip; fall-aligned reviews are shown separately.</p><div class="scroll"><table><tr><th>Case</th><th>Before v9</th><th>Facts candidate</th><th>Positive reviews after descent</th></tr>'''+rows+'''</table></div></section>
<section><h2>Continuous room replay</h2><p>One staged fall repeated six times, with a normal-lean warmup and no gaps.</p><div class="scroll"><table><tr><th>Build</th><th>Falls with check-in / 6</th><th>Off-event check-ins</th><th>Duplicates</th><th>Median frame age (s)</th><th>Ending frame age (s)</th><th>Spoken replies cleared</th></tr>'''+continuous+'''</table></div></section>
<section><h2>Other features</h2><p>Optional local Qwen profile interview; confirmed daily reminders while the app is open; preferred names in safety speech; automatic text-only Gemini fallback on a separate network worker. Profile, observations, camera frames and audio are never attached to cloud requests. API costs are authorized and the app caps requests at 50/day.</p></section>
<section><h2>Limits</h2><ul>'''+''.join('<li>'+html.escape(s)+'</li>' for s in data['limitations'])+'''</ul></section>'''
    (OUT/'comparison.html').write_text(page)
    print(json.dumps({'counts':data['raw_counts'],'fall_aligned_cases':sum(bool(c['fall_aligned_positive_reviews']) for c in cases),'continuous_builds':list(data['continuous'])}))
if __name__=='__main__':main()
