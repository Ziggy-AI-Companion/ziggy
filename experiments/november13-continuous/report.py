"""Local comparison report; no footage or transcripts are uploaded."""
import html,json,statistics
from pathlib import Path
from summarize import summarize,OUT
ROOT=Path(__file__).resolve().parents[2]

def main():
    before=summarize('baseline-3696d34');after=summarize('candidate-v9')
    quick=OUT/'regression-v9/comparison.json'
    original=json.loads((ROOT/'experiments/november13-cosmos/results/cosmos-only-v4/comparison.json').read_text())
    old={r['id']:r for r in original['cases']}
    new=json.loads(quick.read_text()) if quick.exists() else {'completed':0,'cases':[],'counts':{}}
    paired=[{'id':r['id'],'before':old[r['id']]['classification'],'after':r['classification'],
             'older_canary':old[r['id']]['previous_canary']} for r in new['cases']]
    lost=[r['id'] for r in paired if r['before']=='TP' and r['after']!='TP']
    recovered=[r['id'] for r in paired if r['before']=='FN' and r['after']=='TP']
    lost_replay=[a['cycle'] for a,b in zip(before['fall_events'],after['fall_events'])
                 if a['new_incidents'] and not b['new_incidents']]
    same=[(a['first_checkin_seconds_from_onset'],b['first_checkin_seconds_from_onset'])
          for a,b in zip(before['fall_events'],after['fall_events']) if a['new_incidents'] and b['new_incidents']]
    timing={'matched_fall_repetitions':len(same),'before_median_seconds':statistics.median(a for a,b in same) if same else None,
            'after_median_seconds':statistics.median(b for a,b in same) if same else None}
    result={'baseline_commit':'3696d34','continuous_before':before,'continuous_after':after,
            'paired_onset_timing':timing,'regression_completed':new['completed'],
            'regression_before':original['counts'],'regression_after':new['counts'],
            'lost_detections':lost,'recovered_falls':recovered,'lost_replay_cycles':lost_replay,'per_file':paired,
            'software_checks':json.loads((OUT/'unit-comparison.json').read_text())}
    esc=lambda v:html.escape(str(v))
    metrics=[('Fall repetitions flagged',str(before['fall_phases_flagged'])+'/6',str(after['fall_phases_flagged'])+'/6'),
             ('Fall repetitions with a new check-in',str(before['fall_phases_with_new_checkin'])+'/6',str(after['fall_phases_with_new_checkin'])+'/6'),
             ('Off-event check-ins',before['off_event_incidents'],after['off_event_incidents']),
             ('Extra incidents during an already detected fall',before['duplicate_incidents_during_same_fall'],after['duplicate_incidents_during_same_fall']),
             ('Median reviewed-frame age',str(before['live_review_age_seconds']['median'])+' s',str(after['live_review_age_seconds']['median'])+' s'),
             ('95th-percentile reviewed-frame age',str(before['live_review_age_seconds']['p95'])+' s',str(after['live_review_age_seconds']['p95'])+' s'),
             ('Reviewed-frame age at end of stream',str(before['last_live_review_age_seconds'])+' s',str(after['last_live_review_age_seconds'])+' s'),
             ('Spoken replies clearing incidents',str(before['spoken_loops_passed'])+'/'+str(before['spoken_loops']),str(after['spoken_loops_passed'])+'/'+str(after['spoken_loops'])),
             ('Unique selected source frames',before['unique_source_samples'],after['unique_source_samples']),
             ('Source tail after last reviewed frame at shutdown',str(before['source_tail_after_last_reviewed_frame_seconds'])+' s',str(after['source_tail_after_last_reviewed_frame_seconds'])+' s'),
             ('Effective selected samples/second',before['effective_sample_hz'],after['effective_sample_hz']),
             ('Longest interval between selected frames',before['sample_gap_seconds']['max'],after['sample_gap_seconds']['max']),
             ('Processing errors',before['review_errors'],after['review_errors'])]
    table=''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row)+'</tr>' for row in metrics)
    points=lambda s:' '.join(f'{55+r["seconds"]/170*900:.1f},{260-r["age"]/50*225:.1f}' for r in s['lag'])
    chart=f'<svg viewBox="0 0 1000 315" role="img" aria-label="Review delay over continuous playback"><path d="M55 30V260H955" fill="none" stroke="#6b778a"/><polyline points="{points(before)}" fill="none" stroke="#b45309" stroke-width="3"/><polyline points="{points(after)}" fill="none" stroke="#166b63" stroke-width="3"/><g fill="#334155" font-size="14"><text x="10" y="263">0 s</text><text x="4" y="37">50 s</text><text x="55" y="286">0 s of playback</text><text x="825" y="286">166 s of playback</text><text x="220" y="22">Age of newest sampled frame when its review finishes</text><text x="280" y="309" fill="#b45309">Before</text><text x="400" y="309" fill="#166b63">After</text></g></svg>'
    regrows=''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in [r['id'],r['before'],r['after'],r['older_canary']])+'</tr>' for r in paired)
    fallrows=''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in [a['cycle'],a['first_checkin_seconds_from_onset'] if a['new_incidents'] else 'No signal',b['first_checkin_seconds_from_onset'] if b['new_incidents'] else 'No signal'])+'</tr>' for a,b in zip(before['fall_events'],after['fall_events']))
    complete=new['completed']==20
    passed=(complete and not lost and not lost_replay and not after['review_errors']
            and after['fall_phases_flagged']>=before['fall_phases_flagged']
            and after['fall_phases_with_new_checkin']>=before['fall_phases_with_new_checkin']
            and after['off_event_incidents']<=before['off_event_incidents']
            and after['live_review_age_seconds']['p95']<before['live_review_age_seconds']['p95']
            and not result['software_checks']['new_failure_names'])
    status=('Small-test acceptance checks passed; broader accuracy is not established.' if passed else
            'Regression still running; no acceptance decision yet.' if not complete else
            'Not accepted: previously detected falls were missed. Do not merge.' if lost else
            'Not accepted: continuous-test criteria were not all met. Do not merge.')
    tone='#166b63' if passed else '#9c3c17'
    tint='#e9f5f2' if passed else '#fff0e6'
    result.update(accepted=passed,acceptance_status=status)
    (OUT/'comparison.json').write_text(json.dumps(result,indent=2))
    seconds=lambda x:'not available' if x is None else f'{x:.2f} s'
    onset=[e['first_checkin_seconds_from_onset'] for e in after['fall_events'] if e['new_incidents']]
    onset_range=f'{min(onset):.2f} to {max(onset):.2f} seconds' if onset else 'not available'
    next_step=('Use Start test / End test for a longer natural typing and reaching session, including a new staged event after reassurance.'
               if passed else 'Keep this revision experimental. A baseline-derived prompt recovered only one of four lost cases on identical saved frames; that diagnostic prompt was not installed. Next isolate temporal-window effects before further prompt tuning or fine-tuning. Restore the lost detections before another live acceptance test.')
    counts=new['counts'];fallcount=counts.get('TP',0)+counts.get('FN',0)
    doc=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>November 13 continuous safety fixes</title><style>
body{{font:16px/1.6 system-ui;max-width:1100px;margin:36px auto;padding:0 24px;background:#f6f8fb;color:#162638}}h1,h2{{line-height:1.2}}table{{border-collapse:collapse;width:100%;background:white}}th,td{{padding:10px;text-align:left;border-bottom:1px solid #d5dee9;vertical-align:top}}.scroll{{overflow:auto}}.status{{border-left:5px solid {tone};padding:16px;background:{tint}}}.chart{{background:white;padding:16px;margin:20px 0}}a{{color:#1558a2}}code{{background:#e8edf4;padding:2px 4px}}
</style><h1>Backlog and repeated check-ins</h1><p>Local <b>November-13th</b> · before: <code>3696d34</code> · after: frozen <code>candidate-v9</code> · no merge or push</p><p class="status">{esc(status)}</p>
<h2>Continuous test at live-camera resolution</h2><p>166.4 seconds of uninterrupted room footage: 30 seconds of ordinary close leaning, then six repeats of the same recorded staged fall and recovery. Safety images are 960×540 in both builds. There are no neutral gaps inside this stream. The six repetitions are <b>one source case</b>, not six independent accuracy observations. Both builds get the same drain window. The old build still had 17.4 seconds of source footage unreviewed when the test stopped; its final fall repetition was not assessed within the window. These are end-to-end results, not isolated model recall.</p><table><tr><th>Measure</th><th>Before</th><th>After</th></tr>{table}</table><div class="chart">{chart}</div>
<p>On the {timing['matched_fall_repetitions']} repetitions that started check-ins in both builds, median time from the approximate annotated onset to incident creation changed from <b>{seconds(timing['before_median_seconds'])} to {seconds(timing['after_median_seconds'])}</b>. Across the {after['fall_phases_with_new_checkin']} candidate cycles with a check-in it ranged from {onset_range}. This is incident-creation latency, not acoustically measured speech onset. The stricter criterion requires two sampled frames inside the annotated fall interval and scores {after['fall_phases_flagged']}/6; the incident-count criterion includes earlier precautionary check-ins. Onset annotation is approximate.</p><table><tr><th>Repetition</th><th>Before: seconds from onset to incident</th><th>After: seconds from onset to incident</th></tr>{fallrows}</table>
<h2>Same 20-file development regression</h2><p>{new['completed']}/20 complete. Before: 12/16 fall videos signaled, 2/4 non-fall videos signaled. After so far: {counts.get('TP',0)}/{fallcount} fall videos signaled, {counts.get('FP',0)} non-fall check-ins. Lost prior detections: <b>{esc(', '.join(lost) or 'none among completed files')}</b>. Recovered falls: {esc(', '.join(recovered) or 'none yet')}.</p><div class="scroll"><table><tr><th>File</th><th>Before this fix</th><th>After</th><th>Older combined canaries</th></tr>{regrows}</table></div><p>This regression reuses the earlier 640×480 rendering and 60-second gaps for comparability. The separate continuous test above measures live-sized inputs without those gaps. The sample contains 12 historical misses, four known detections and four non-falls.</p>
<h2>What changed</h2><ul><li>Consume up to ten queued samples per review, retaining one overlap frame. Start as soon as two fresh samples exist; do not wait to fill a batch. The 2 Hz selection rate, 960-pixel live detail, chronological queue and retry behavior remain intact.</li><li>Keep acknowledged-event timing and identity in the prompt, but omit the old visual description so it cannot be copied as a new observation.</li><li>Merge a continuing, acknowledged concern only when the model explicitly marks the same event and no new hazardous transition. New or uncertain events and severe danger still trigger; no blanket cooldown was added. A return to ordinary activity, loss of visibility, capture interruption or monitoring restart ends the previous acknowledgment’s scope.</li><li>Make ordinary supported leaning explicit in the prompt and reserve soft check-ins for genuine posture uncertainty.</li><li>Remove a redundant capture timing threshold that could skip scheduled camera ticks. The timer still runs every 250 ms and safety selection still uses the same 0.5-second threshold.</li><li>Show “video review delayed” when recently completed inference is still reviewing old frames.</li></ul>
<p>Software validation: 53 focused Python checks and 224 browser checks pass. The full Python suite has 164 passes and the same 25 pre-existing failing test names, with no newly failing names.</p>
<p>The first revision was rejected: it treated a new fall as continuation of an older acknowledged event. Its partial results remain saved separately; they are not pooled into this revision. A later intermediate revision detected only 3/6 continuous repetitions and was also rejected. A further revision missed a short dataset fall across review boundaries. Larger windows also lost detections. The final revision uses eight-frame reviews, expires acknowledgment suppression independently of model context, and fixes skipped capture ticks. The complete preceding 20-file run scored 11/16 falls and was rejected; it is not combined with this build.</p><h2>Limits and next live check</h2><p>This is a small development test, not proof of zero missed falls. The repeated recording includes artificial cuts, limited floor visibility and normal close leaning rather than a full natural typing session. Speech reassurance is prerecorded and enters through the browser microphone path. Fire, smoke, violence and multiple-person identity separation are not validated here. Some historical fall misses may remain. The model still sometimes produces longer descriptions than requested.</p><p>{next_step} Measure repeated questions and frame age as well as detection. No source video or transcript has been uploaded.</p><p><a href="comparison.json">Detailed local metrics</a> · <a href="runtime.diff">Local code changes</a> · <a href="lost-case-diagnostics.json">Lost-case traces</a> · <a href="prompt-probe/summary.json">Prompt-only diagnostic</a> · <a href="candidate-v9/summary.json">Candidate evidence</a> · <a href="baseline-3696d34/summary.json">Baseline evidence</a></p></html>'''
    (OUT/'comparison.html').write_text(doc)
    print(json.dumps({'regression_completed':new['completed'],'lost_detections':lost,'recovered_falls':recovered,'paired_onset_timing':timing,'accepted':passed},indent=2))

if __name__=='__main__':main()
