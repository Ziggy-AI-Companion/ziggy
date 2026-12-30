"""Score verified camera playback and visible check-ins; keep model errors separate."""
import json
from pathlib import Path
from statistics import median

OUT = Path(__file__).resolve().parent / 'results'


def read(path):
    return json.loads(path.read_text())


def middle(values):
    return round(median(values), 3) if values else None


def cases(model, groups, onsets):
    scored = []
    for index, group in enumerate(groups):
        folder = OUT / model / f'batch-{index}'
        report = read(folder / 'report.json')
        reviews = [json.loads(line)['trace'] for line in (folder / 'evidence/reviews.jsonl').read_text().splitlines()]
        roles = read(folder / 'model-roles.json')
        if set(trace['vision_model'] for trace in reviews if 'vision_model' in trace) != {roles['vision']}:
            raise ValueError('Observer identity mismatch')
        for row, clip in zip(group, report['clips'], strict=True):
            assert row['id'] == clip['id']
            start, end = clip['source_start'], clip['source_end']
            visible = []
            if start and end:
                for trace in reviews:
                    times = [trace['frame_times'][i] for i in trace.get('observer_indices', [])]
                    if any(start <= t <= end for t in times):
                        visible.append((trace, times))
            signaled = bool(clip['new_incidents'])
            covered = bool(clip['preview_verified'] and clip['reviews'] and visible and
                           not clip['incident_without_signal'])
            valid = covered and not clip['safety_errors']
            score = ('TP' if signaled else 'FN') if row['positive'] else ('FP' if signaled else 'TN')
            result = dict(id=row['id'], source=row['source'], fall=row['positive'],
                          score=score if valid else 'unscored', visible_checkin=signaled,
                          observed_workflow_score=score if covered and (valid or signaled) else 'unscored',
                          clip_start_to_signal_s=clip['seconds_to_signal'], errors=clip['safety_errors'],
                          review_seconds=[round(t['total_ms']/1000, 3) for t,_ in visible
                                          if t.get('status') == 'ok' and 'total_ms' in t],
                          onset_aligned_signal_s=None)
            if row['positive'] and signaled and covered:
                lower, upper = onsets[row['id']]
                onset = (lower + upper) / 2
                times_by_id = {t['incident_id']:times for t,times in visible
                               if t.get('disposition') == 'incident_created'}
                incidents = [e for e in report['incident_events'] if e['event'] == 'incident']
                for e in incidents:
                    if e['id'] not in clip['new_incidents']:
                        continue
                    times = times_by_id.get(e['id'], [])
                    stop = min((v['at'] for v in incidents if v['at'] > e['at']), default=float('inf'))
                    badge = next((t for t,s in report['preview']['badges'] if
                                  e['at']-.1 <= t < stop and s.startswith(('RED','AMBER'))), None)
                    if badge is not None and any(start+upper <= t <= end for t in times):
                        result['onset_aligned_signal_s'] = round(badge-start-onset, 3)
                        break
            scored.append(result)
    return scored


def main():
    protocol = read(OUT / 'protocol.json')
    onsets = read(OUT.parent / 'onsets.json')['events']
    results = {name:cases(name, protocol['groups'], onsets) for name in ('balanced', 'cosmos')}
    clean = set.intersection(*({c['id'] for c in rows if c['score'] != 'unscored'} for rows in results.values()))
    common = set.intersection(*({c['id'] for c in rows if c['onset_aligned_signal_s'] is not None
                                 and c['id'] in clean}
                                for rows in results.values()))
    alerted = set.intersection(*({c['id'] for c in rows if c['fall'] and c['visible_checkin']}
                                 for rows in results.values()))
    summary = {}
    for name, rows in results.items():
        counts = {key:sum(r['score']==key for r in rows) for key in ('TP','FN','TN','FP','unscored')}
        seconds = [s for c in rows for s in c['review_seconds']]
        aligned = [c['onset_aligned_signal_s'] for c in rows if c['id'] in common]
        summary[name] = dict(counts=counts,
                             observed_workflow_counts={key:sum(r['observed_workflow_score']==key for r in rows)
                                                       for key in ('TP','FN','TN','FP','unscored')},
                             paired_clean_correct=sum(c['id'] in clean and c['score'] in ('TP','TN') for c in rows),
                             delivered_falls=sum(c['fall'] and c['visible_checkin'] for c in rows),
                             workflow_correct=sum(c['observed_workflow_score'] in ('TP','TN') for c in rows),
                             common_clip_start_to_signal_s=middle([c['clip_start_to_signal_s'] for c in rows
                                                                     if c['id'] in alerted]),
                             visible_frame_reviews=len(seconds),
                             median_review_s=middle(seconds), common_onset_to_signal_s=middle(aligned),
                             onset_aligned_falls=sum(c['onset_aligned_signal_s'] is not None for c in rows))
    output = dict(summary=summary, paired_clean_files=sorted(clean), common_onset_cases=sorted(common),
                  common_alerted_falls=sorted(alerted), cases=results,
                  scope='12 matched video files, 60 s neutral gaps, visible badge latency; onset estimated from source frames.')
    (OUT / 'comparison.json').write_text(json.dumps(output, indent=2)+'\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
