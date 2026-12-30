# Local continuous safety regression

Development worktree: `November-13th`. No merge or push is part of this experiment.
Cosmos owns monitoring and safety; Qwen remains the conversation model.

## Inputs and protocol

`replay.py` uses the existing private recording under
`live_observation/recordings/20261113-124333-76b7df/camera.webm`.
It keeps the native 1280×720 camera input and 960×540 safety samples. A 30-second
normal-lean warmup is followed by six repeats of the same staged fall and recovery,
with no blank gaps inside the 166.4-second stream. One source case repeated six times
is not six independent fall cases. The edits are artificial and do not replace a
natural live typing test. Gray lead/tail frames establish preview timing and are
excluded from sustained-backlog measurements.

Reassurance is prerecorded speech played through the browser microphone path.
Every check-in must resolve through transcription and the normal incident controller.
No transcript or safety action is injected into the app.

`regression.py` reuses the exact earlier 20-file `cosmos-only-v4` playlist:
12 historical misses, four known detections and four non-falls. It preserves
640×480 rendering, file order and 60-second gaps. This checks case retention;
the separate room replay checks sustained throughput. It does not run all 1,030 files.

## Running locally

First check for another app/test using the GPU. The two scripts share an advisory
lock but cannot lock unrelated launchers. Use the existing `vlm/.venv/bin/python`.
Both runners assert Metal availability and load existing local models offline.
No installation, purchase or external upload is required.

The baseline archive is frozen from commit `3696d34`. The candidate archive and
source hashes are frozen before replay. Completed results are retained, not overwritten.
For a new candidate, use a new revision label and update the matching label in
`regression.py` and `report.py`.

```sh
vlm/.venv/bin/python -B experiments/november13-continuous/replay.py candidate-v9 --freeze
vlm/.venv/bin/python -B -u experiments/november13-continuous/replay.py candidate-v9
vlm/.venv/bin/python -B -u experiments/november13-continuous/regression.py
vlm/.venv/bin/python -B experiments/november13-continuous/report.py
```

These commands depend on the existing local recording and previously frozen dataset
playlist. Private clips, generated frames, transcripts and results are ignored by Git.
Only test code and this protocol belong in the repository.

## Acceptance and limitations

Compare to the immediately preceding local build, not only the older nightly baseline.
Require no lost prior detections among all 20 files, valid preview/coverage, no review
errors, fewer unnecessary questions, and a bounded review backlog. Report decision
latency separately from speech playback and frame age.

The first revision passed the continuous room replay but was rejected when a later
fall was incorrectly suppressed as the continuation of an old acknowledgment. Its
partial regression is retained under `results/regression-v1`; it is never pooled with
the final revision. Revision 2 was interrupted to add a capture-gap safeguard. Revision 3 was rejected
after detecting only 3/6 continuous fall repetitions. Revision 4 broadens the general
descent rule: an apparently controlled or deliberate move to a low lying position
is not reassurance. Stable supported seated activity remains ordinary monitoring.

A small development sample cannot establish unchanged accuracy on the full dataset.
Fire, smoke, violence, multiple people, prolonged stillness and long ordinary typing
sessions require separate coverage. Previously missed falls may remain missed.

Revision 4 missed a short dataset fall with fragmented temporal evidence. Revision 5
uses up to ten frames with three overlapping frames, preserving more of each transition
across review boundaries. Selection cadence and live image detail are unchanged.

Revision 5 was interrupted when fixed overlap added backlog. Revision 6 keeps up to
three context frames for short windows and reduces overlap to one when needed to
process queued new frames. It never skips selected new frames. Intermediate results
are development evidence, not independent validation or pooled final accuracy.

Revision 6 also lost detections in the continuous replay. Revision 7 returns to the
eight-frame / one-overlap configuration of revision 1. It retains the recent
acknowledgment as model context, but the controller independently expires its
permission to suppress a new incident after ordinary activity or visibility loss.

Revision 7 completed the 20-file screen at 11/16 falls, versus 12/16 before. It was
rejected. Revision 8 removes a redundant 250 ms capture guard inside a timer already
running every 250 ms; early/jittered ticks must not be skipped. The safety selection
threshold, image resolution, prompt and eight-frame queue remain unchanged.

Revision 8 triggered on all six continuous fall repetitions, with one off-event
check-in and no repeat incidents. Its review age still reached 24.8 seconds. Revision 9
raises the maximum batch to ten with one overlap, to handle the steadier camera
capture. It keeps the revision-8 prompt and sample-selection threshold.

## Final result

Revision 9 completed the continuous replay and all 20 regression files. It is **not
accepted**: fall signals fell from 12/16 to 9/16, with four prior detections lost and
one recovered. Non-fall check-ins fell from 2/4 to 1/4. Continuous backlog improved
from 45.1 to 7.6 seconds; off-event check-ins fell from six to zero, and all five
prerecorded replies cleared their incidents. One of six repeated falls still missed.

The prompt-only `probe.py` diagnostic recovered one of four lost cases using a
baseline-derived prompt on identical saved frames. It is not an end-to-end score,
and its prompt was not installed. Next isolate temporal-window effects without
mixing revisions or treating fewer alarms as evidence of preserved fall recall.
