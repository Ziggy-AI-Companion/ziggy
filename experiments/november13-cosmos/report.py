"""Summarize a frozen screen without pooling different candidate revisions."""
import html
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
OUT = HERE / 'results' / 'cosmos-only-v4'


def read(path):
    return json.loads(path.read_text())


def stats(values):
    values = sorted(values)
    return {'n': len(values), 'median': round(median(values), 3) if values else None,
            'p95': round(values[max(0, math.ceil(len(values) * .95)-1)], 3) if values else None,
            'max': round(max(values), 3) if values else None}


def arm_summary(folder):
    reports = [read(p) for p in sorted(folder.glob('batch-*/report.json'))]
    traces = []
    for path in sorted(folder.glob('batch-*/evidence/reviews.jsonl')):
        traces.extend(json.loads(line)['trace'] for line in path.read_text().splitlines())
    real = [t for t in traces if t.get('observer_indices')]
    successful = [t for t in real if t.get('status') == 'ok']
    loops = [r for report in reports for r in report['spoken_loops']]
    clips = [c for report in reports for c in report['clips']]
    return {
        'clips': len(clips),
        'real_reviews': len(real),
        'review_errors': sum(t.get('status') == 'error' for t in real),
        'review_seconds': stats([t['vision_ms']/1000 for t in successful if 'vision_ms' in t]),
        'total_review_seconds': stats([t['total_ms']/1000 for t in successful if 'total_ms' in t]),
        'newest_frame_age_at_review_start_seconds': stats([
            max(0, t['started_at']-max(t['frame_times'][i] for i in t['observer_indices']))
            for t in successful]),
        'actions': dict(Counter(t.get('final_action') for t in successful)),
        'spoken_loops': len(loops),
        'spoken_loops_passed': sum(r['passed'] for r in loops),
        'reply_to_resolution_seconds': stats([r['seconds_reply_to_resolution'] for r in loops
                                               if r.get('seconds_reply_to_resolution') is not None]),
        'clips_with_multiple_checkins': [c['id'] for c in clips if len(c['new_incidents']) > 1],
        'unattributed_incidents': sum(len(r.get('unattributed_incident_ids', [])) for r in reports),
        'clip_results': [{'id': c['id'], 'signal_seconds': c.get('seconds_to_signal'),
                         'signaled': bool(c['new_incidents']), 'errors': c.get('safety_errors', 0)} for c in clips],
    }


def main():
    comparison = read(OUT / 'comparison.json')
    summary = {
        'candidate_revision': 'cosmos-only-v4',
        'comparison': comparison,
        'candidate_quick': arm_summary(OUT / 'candidate-quick'),
        'fresh_main_smoke': arm_summary(OUT / 'main-smoke'),
        'candidate_smoke': arm_summary(OUT / 'candidate-smoke'),
        'unit_tests': read(HERE / 'results' / 'unit-comparison.json'),
    }
    summary['earlier_canary_detections_lost'] = [c['id'] for c in comparison['cases']
        if c['previous_canary'] == 'TP' and c['classification'] == 'FN']
    (OUT / 'summary.json').write_text(json.dumps(summary, indent=2))
    esc = lambda value: html.escape(str(value))
    count = comparison['counts']
    baseline = comparison['matched_baseline']
    previous = Counter(c['previous_canary'] for c in comparison['cases'])
    def score_row(name, values):
        tp, fn = values.get('TP', 0), values.get('FN', 0)
        recall = f'{100*tp/(tp+fn):.1f}%' if tp+fn else '—'
        return '<tr>' + ''.join(f'<td>{esc(v)}</td>' for v in
            (name, f'{tp}/{tp+fn}', recall, values.get('FP', 0), values.get('TN', 0), values.get('unscored', 0))) + '</tr>'
    table = ''.join([score_row('Historical nightly baseline', baseline),
                     score_row('Historical combined canaries (multiple builds)', previous),
                     score_row('Cosmos-only v4 (this run)', count)])
    cases = ''.join('<tr>' + ''.join(f'<td>{esc(v)}</td>' for v in
        (c['id'], c['baseline'], c['previous_canary'], c['classification'],
         c['candidate_signal_seconds'] if c['candidate_signal_seconds'] is not None else '—')) + '</tr>'
        for c in comparison['cases'])
    q = summary['candidate_quick']
    limits = ''.join(f'<li>{esc(x)}</li>' for x in comparison['limitations'])
    limits += '<li>Fall detection means a visible check-in on a labeled fall video. It does not prove that the question occurred after the physical fall.</li>'
    limits += '<li>Four non-fall controls cannot establish a real-world false-alarm rate. No fire, smoke or violence benchmark was run.</li>'
    limits += '<li>Sampling and parser changes were guided by earlier attempts on part of this sample. This is a development screen, not an untouched validation set.</li>'
    limits += '<li>The microphone uses a prerecorded spoken reassurance in the browser. Live room acoustics and simultaneous long conversations require separate testing.</li>'
    smoke = ''
    for name, key in [('Unchanged local main', 'fresh_main_smoke'), ('Current candidate', 'candidate_smoke')]:
        arm = summary[key]
        smoke += f'<h3>{esc(name)}</h3><p>Total safety review median: {arm["total_review_seconds"]["median"]} s. Spoken replies resolved: {arm["spoken_loops_passed"]}/{arm["spoken_loops"]}.</p><table><tr><th>Video</th><th>Check-in</th><th>Seconds from clip start</th></tr>'
        smoke += ''.join('<tr>'+''.join(f'<td>{esc(v)}</td>' for v in
            (r['id'], 'Yes' if r['signaled'] else 'No', r['signal_seconds'] if r['signal_seconds'] is not None else '—'))+'</tr>'
            for r in arm['clip_results'])+'</table>'
    decision = ('FAIL: candidate loses previously detected falls or has incomplete/invalid evidence.'
                if comparison['baseline_detection_regressions'] or summary['earlier_canary_detections_lost'] or count.get('unscored') or comparison['completed'] != comparison['planned']
                else 'Small screen completed. This is not proof of preserved full-dataset accuracy.')
    doc = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>November 13 Cosmos-only test</title><style>
body{{font:16px/1.55 system-ui;max-width:1100px;margin:40px auto;padding:0 24px;color:#152333;background:#f7f9fc}}
h1,h2{{line-height:1.2}}table{{border-collapse:collapse;width:100%;background:white}}th,td{{padding:10px;text-align:left;border-bottom:1px solid #d8dfe8}}.scroll{{overflow:auto}}pre{{overflow:auto;background:#edf1f6;padding:16px;font-size:13px}}.status{{border-left:5px solid #aa6230;background:#fff2df;padding:16px}}a{{color:#1557a6}}
</style><h1>Cosmos monitoring · Qwen conversations</h1>
<p>Local branch <b>November-13th</b> · frozen candidate <b>cosmos-only-v4</b> · no merge or push</p>
<p class="status">{esc(decision)}</p>
<p>{comparison['completed']} of {comparison['planned']} clips completed, including {comparison['previous_misses_completed']} historical misses. The sample deliberately overrepresents difficult falls; its recall is not a population estimate.</p>
<h2>Same-file comparison</h2><div class="scroll"><table><tr><th>Build</th><th>Fall videos with check-in</th><th>Fall-video check-in rate</th><th>Non-fall check-ins</th><th>Quiet non-falls</th><th>Unscored</th></tr>{table}</table></div>
<p>Baseline detections lost: {esc(', '.join(comparison['baseline_detection_regressions']) or 'none')}.</p>
<p>Baseline misses recovered: {esc(', '.join(comparison['baseline_recoveries']) or 'none')}.</p>
<p>Earlier canary detections lost: {esc(', '.join(summary['earlier_canary_detections_lost']) or 'none')}. Earlier canary results mix builds; this is a regression warning, not a fresh paired run of current main.</p>
<h2>Timing and audio</h2><p>Successful Cosmos review time: median {q['review_seconds']['median']} s; p95 {q['review_seconds']['p95']} s. Review errors: {q['review_errors']}.</p>
<p>Spoken reassurance resolved {q['spoken_loops_passed']}/{q['spoken_loops']} check-ins; median reply-to-resolution {q['reply_to_resolution_seconds']['median']} s. Videos with repeated check-ins: {esc(', '.join(q['clips_with_multiple_checkins']) or 'none')}.</p>
<pre>{esc(json.dumps(comparison['matched_detected_fall_latency'], indent=2))}</pre>
<h2>Per-video evidence</h2><div class="scroll"><table><tr><th>Video</th><th>Nightly baseline</th><th>Combined prior canaries</th><th>Current</th><th>Seconds from clip start to signal</th></tr>{cases}</table></div>
<h2>What the misses show</h2><p>In urfd-fall-29 and urfd-fall-27, the final 2 Hz run included visible frames of the person on the floor. Cosmos nevertheless described ordinary bending or a controlled descent and chose monitor. This is a perception/decision failure as well as a sampling concern. Restoring more frames alone is not proven to solve it.</p>
<h2>Fresh local-main smoke comparison</h2><p>This separate two-clip comparison uses unchanged local main, which already includes earlier merged canary work. It is different from the historical nightly baseline above.</p>{smoke}
<h2>Software checks</h2><p>43 focused Python checks and 223 browser JavaScript checks pass. The full Python suite has 154 passes and 25 failures; the same 25 test names fail on unchanged main (142 passes). No newly failing test names. Legacy worker contracts and missing legacy manifests still need maintenance.</p>
<h2>Limits</h2><ul>{limits}</ul><p>Source hashes, frozen playlists, traces and report JSON are retained beside this report. Earlier development runs are separate and are not pooled into v4 scores.</p>
</html>'''
    (OUT / 'summary.html').write_text(doc)
    print(json.dumps({k: v for k, v in summary.items() if k not in ['comparison', 'unit_tests']}, indent=2))


if __name__ == '__main__':
    main()
