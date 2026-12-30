# November 13 local candidate: Cosmos owns monitoring and safety

This candidate is on `November-13th`; it has not been merged. The historical October design below does not describe the current safety path.

- Cosmos produces a compact structured observation and safety decision in one pass. Qwen does not inspect images or gate safety decisions.
- Dense browser capture remains nominally 4 Hz. Safety explicitly selects approximately 2 Hz, with at most ten selected frames per review and one overlap frame. Selection reduces temporal coverage; preserved detection must be evaluated, not assumed. An initial 1 Hz screen skipped important posture changes in short falls.
- The 250 ms capture timer no longer applies a second elapsed-time threshold that could skip jittered ticks. The chronological selected-frame queue retains failed batches for retry. Overflow and stale coverage remain visible faults; there is no silent eviction.
- Soft concerns use a neutral check-in; possible falls use a specific tentative question. A second unanswered soft check-in remains unconfirmed rather than asserting severe danger from silence alone. New direct or severe evidence can upgrade it.
- The application manages timers, speech and incident state. Clear reassurance resolves directly after transcription. Qwen interprets ambiguous verbal responses and handles ordinary conversations.
- Last-known object-location questions retrieve observations first; missing history can request a fresh Cosmos view. Explicit current-view questions still request fresh evidence. Visual answers retain grounding checks.
- Both models remain resident on one inference worker. This is role separation, not simultaneous GPU inference.
- Dataset-example retrieval is disabled for the Cosmos safety path. Observation storage and conversation history retrieval remain active.

Validation uses `experiments/november13-cosmos/evaluate.py --quick`: a frozen 20-file sample (12 previous misses, four known detections, four non-falls), with 60-second gaps. Saved nightly baseline scores are reused; a separate two-clip smoke test compares fresh main and candidate runs. The full 1,030-file run is NOT started unless explicitly selected with `--full`.

Raw evidence and transcripts stay in ignored local results. Clip-start latency is not physical fall-onset latency. Neutral gaps do not establish sustained room throughput. Fire, smoke and violence recognition are not validated by fall datasets.

## Continuous backlog experiment — November 13, 2026

**Candidate `cosmos-continuous-v9` is not accepted. Keep it local and unmerged.**
The operational changes improve throughput and repeated check-ins, but do not meet
fall-detection preservation. The previous local build is `3696d34`; this comparison
is not a fresh run of the older nightly/main build.

- Reviews consume up to ten chronological selected frames, with one overlap, without waiting to fill a batch. Image detail and the 0.5-second safety-selection threshold remain unchanged.
- Recent acknowledgment identity/timing remains model context; old visual prose and old speech text are omitted. Explicit continuing-event metadata can suppress repeats only while the controller's acknowledgment scope remains valid. Ordinary activity, lost visibility, capture gaps, failures and monitoring restarts end that scope. New/unknown events and severe danger bypass suppression.
- The UI reports delayed video review when recently completed work is still reviewing old frames. Qwen remains on conversations; it does not gate Cosmos safety decisions.

| Measure | Before | Current experiment |
| --- | --- | --- |
| New check-ins across six repetitions of one recorded fall | 4/6 | 5/6 |
| Off-event check-ins in that continuous stream | 6 | 0 |
| Extra incidents during the same fall | 1 | 0 |
| Reviewed-frame age at end of visible stream | 45.1 s | 7.6 s |
| Matched onset-to-incident median (four repetitions) | 43.1 s | 9.8 s |
| Fall files signaled in the separate 20-file screen | 12/16 | 9/16 |
| Non-fall files signaled | 2/4 | 1/4 |

All five prerecorded reassurance loops in the current continuous replay resolved.
No review errors occurred. The baseline still had 17.4 seconds of footage unreviewed
at the fixed test cutoff; the candidate's final reviewed frame was 0.4 seconds before
the source ended. These are end-to-end results, not isolated classifier recall.

The 20-file screen includes 12 historical misses, four known detections and four
non-falls, with the same 60-second gaps and order as the earlier screen. It lost
`gmd-Subject_2-Fall-20`, `gmd-Subject_2-Fall-15`, `ofsyn-fall-fall_yo_194` and
`gmd-Subject_2-Fall-23`, while recovering `urfd-fall-27`. The lost cases returned
`monitor`; the controller did not suppress their check-ins. A prompt-only diagnostic
on identical saved image bundles recovered one of those four with a baseline-derived
prompt. That diagnostic is not a new end-to-end score and was not installed.

Validation: 53 focused Python checks and 224 browser checks pass. The complete Python
suite has 164 passes and the same 25 pre-existing failing names. Source hashes match
the frozen runtime. Private recordings, frames, transcripts and generated reports stay
in ignored local results under `experiments/november13-continuous/results/`.

Next isolate temporal-window effects on the saved frames before further prompt tuning
or fine-tuning. The six repeated events are one source case, and this development
sample does not establish accuracy on all 1,030 files, natural extended typing, fire,
smoke, violence or multiple people. Live monitoring remains off after this experiment.

## Previous reduced development test — November 13, 2026

The frozen `cosmos-only-v4` run completed 20 videos: 12 historically missed falls, four previously detected falls and four non-fall controls. Keep this candidate experimental: it loses three detections from earlier canary results.

| Build | Fall videos with a check-in | Non-fall videos with a check-in |
| --- | --- | --- |
| Saved nightly baseline | 5/16 | 3/4 |
| Combined earlier canary results (multiple builds) | 14/16 | 0/4 |
| Cosmos-only v4 | 12/16 | 2/4 |

The candidate recovered 8/12 sampled historical misses and preserved all five nightly-baseline detections. It lost `urfd-fall-29`, `urfd-fall-27` and `gmd-Subject_4-Fall-01` relative to earlier canaries, while recovering `ofsyn-fallen-fallen_te_139`. The model still chose `monitor` for some visible descents and uncertain person-down observations; the saved frames show this is not only a sampling problem.

Median total safety review time was 1.90 seconds across 82 reviews, with no processing errors. On the five fall clips signaled by both the historical baseline and this candidate, median clip-start-to-check-in time was 9.87 versus 2.54 seconds. This is not annotated fall-onset latency. All 16 prerecorded spoken-reassurance loops resolved; two videos caused repeat check-ins.

Separately, the same two smoke clips were compared with unchanged local main (`916e340`, which already contains earlier merged canary work). Both builds signaled `urfd-fall-14`: main at 10.61 seconds from clip start, v4 at 4.76 seconds. Median total review time was 4.79 versus 1.93 seconds. Main stayed quiet on the sit-down control; v4 added a check-in. Both v4 spoken replies resolved. These two clips are excluded from the 20-file table.

The 43 focused Python checks and 223 browser checks pass. The full Python suite has 154 passes and the same 25 failing test names seen on unchanged main (142 passes). Legacy worker contracts and missing legacy benchmark manifests remain unresolved.

This sample informed development and is not an untouched validation set. Only 12 of 171 historical misses were included; these rates cannot be generalized to all 1,030 files. Generate the detailed local report with `vlm/.venv/bin/python experiments/november13-cosmos/report.py`; evidence stays under ignored `experiments/november13-cosmos/results/cosmos-only-v4/`.

# Swappable local models — implemented 2026-10-31

The default UI setup is Cosmos **Reason1-7B**, MLX 4-bit, for visual observation and
Qwen3.5-9B, MLX 4-bit, for conversation. This is not Cosmos Reason2.
Both roles use the installed mlx-vlm 0.7.9 backend. Qwen3.5 is multimodal-capable,
but in this split profile its conversation calls receive text only.
No audio or images are sent to a cloud model. Downloads fetch public model files.

```mermaid
flowchart TD
  Camera[Desk Pro camera] --> Buffer[Bounded browser frame buffer]
  Mic[Microphone] --> ASR[Local Whisper transcription]
  Typed[Typed question] --> Brain[Qwen3.5 9B conversation and routing]
  ASR --> Brain
  Buffer --> Vision[Cosmos Reason1 7B observer]
  Brain -->|Fresh visual question| Vision
  Vision -->|Question-specific evidence| Brain
  Vision -->|Monitoring captions| History[24-hour SQLite text history]
  Brain -->|Retrieve only when needed| History
  History -->|Timestamped evidence| Brain
  Brain --> Validate[Reply validation and language checks]
  Validate --> Speech[macOS voice and conversation display]
```

## Boundaries and extension points

- `models.json`: pinned model registry. Role selectors allow independently replacing
  the visual and conversational models. No arbitrary remote code or model URLs.
- `model_store.py`: pinned weight resolution; reuses the existing Cosmos benchmark
  directory when its consolidated MLX container is valid or all indexed shards exist; otherwise downloads the pinned snapshot.
- `model_runtime.py`: validated profile, deduplicated model loading, role lookup,
  and MLX generation adapter. Add a different inference backend here rather than
  coupling it to microphone, camera or conversation controls.
- `app.py`: bounded job lifecycle, cancellation, context orchestration, evidence
  transfer, response validation and metrics. Routing choices are still made by the
  conversation model; Python enforces permissions and executes the selected tool.
- `visual_history.py`: existing 24-hour caption retention and retrieval.
- Browser capture, local Whisper ASR, macOS speech, automatic voice selection,
  continuous listening and interruption handling retain their existing boundaries.

## Scheduling, latency and memory

Both model instances remain resident. One GPU worker executes inference serially;
this is **not simultaneous inference**. Existing conversation preemption cancels
periodic monitoring and avoids an accumulating queue. Cancellation is cooperative
between generated tokens and cannot interrupt an in-flight GPU kernel or model download.

Ordinary dialogue: one constrained routing token, then a text-only reply from Qwen.
History question: routing, optional query generation, SQLite lookup, Qwen reply.
Current-view question: routing, camera capture, bounded Cosmos evidence (220 tokens),
then Qwen reply. A visual answer therefore adds a model pass and may be slower than
single-VLM mode. Evidence is reused across answer-repair attempts for the same frames.
Periodic monitoring uses only Cosmos; it does not invoke the conversational model.

Metrics include model mode, both model identities, per-role inference milliseconds,
model passes, total turn time and existing shared MLX memory measurements. Vision
milliseconds exclude camera/context waiting; total turn time includes those waits.
Memory is process/GPU-wide, not a fictitious sum of independent role allocations.
A text-only Qwen call still retains its model instance, including loaded vision weights.

Profiles load as complete units. Existing models are released before loading the next
profile to avoid a transient four-model memory spike. A failed load leaves no usable
partial profile; choose and load another profile to recover. Same-model roles share
one instance. Single-model comparison preserves the previous direct-image answer path.

## Start and validate on the Mac

1. Stop the previous server with Control-C and launch `launch.command` again.
2. Reload the browser. Keep “Dedicated vision + conversation”, Cosmos for video,
   and Qwen3.5 9B for conversation. Click “Load model setup”.
3. Ask a general question without a camera. Vision time should be zero.
4. Start monitoring, place a distinctive object in view, and wait for a saved caption.
5. Ask where it is now, then where it was previously. Inspect the selected context,
   response accuracy, total latency, and per-role timings.
6. Test English/Hindi switching and interrupt a spoken reply. Confirm listening resumes.
7. Capture memory before loading, after loading, and during monitoring plus conversation.
8. Stop monitoring/conversation before swapping models. Repeat the same questions in
   single-model mode for a fair comparison. No faster-response claim is made yet.

Automated checks cover role selection, no image leakage to the conversation role,
caption provenance, shared-weight deduplication, invalid and partial load behavior,
plus existing routing, privacy, cancellation, history and UI contracts. Metal access was verified with the existing project environment in this November 13 session. Native camera/microphone behavior still requires direct live validation.

## Deliberate limits

The observer can miss or misdescribe small objects; the conversational model cannot
recover a detail omitted from its evidence. Temporal history remains sampled captions,
not a complete video recording. This change does not implement calibrated safety alerts,
emergency contact delivery, a persistent medication scheduler, Gemini access, or clinical
validation. Existing refusal/advice boundaries are retained. Those use cases need their
own deterministic services and acceptance tests, not additional model prompting alone.


## November 13 follow-up (local, not merged)

Cosmos now reports explicit floor-down and loss-of-support facts. Either establishes
at least a check-in; the one-pass safety path and acknowledgment scoping remain.
The queue accepts up to twelve pending samples with one overlap, preserving every
selected sample and reporting failures. Bare Python-cased booleans from Cosmos are
normalized before strict schema validation; quoted evidence and action enums are
not repaired. The small follow-up recovered four targeted misses but increased
non-fall check-ins, so the detector remains experimental.

Qwen's optional local profile interview writes only confirmed, validated settings.
Names personalize safety speech after classification. Wake/sleep settings never
suppress safety. A deterministic local timer handles daily reminders while the app
is open; dismissal is not evidence of medication ingestion.

Optional Gemini fallback is text-only and explicitly authorized for API costs.
It has a separate network worker and sends no history, profile, observations or
media. Qwen retains ordinary conversation and private/profile/visual questions.
The runtime uses the configured local key outside Git, a 50-request daily cap,
a bounded output and network timeout, and no automatic retry. See the follow-up
experiment README for validation, limitations and the comparison with v9.
