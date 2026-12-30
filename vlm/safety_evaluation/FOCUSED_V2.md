# Focused application improvement cycle

Implementation: shared Cosmos observation for safety and 24-hour text memory; 4 fps browser capture within a 120-frame/24 MiB payload cap; eight-frame selection with dense recent motion and earlier context; overdue safety reservation at the next idle GPU boundary; barge-in and queued questions preserve active safety reviews. A completed review yields time for conversation before the next review. Protocol 9 requires server restart plus page refresh.

Safety observations now separate observed changes from uncertainty and other concerns. Qwen is instructed not to treat prior incident hypotheses as corroborating facts. RAG remains optional. This is broad model interpretation, not a fixed hazard detector.

Each safety result includes an ephemeral diagnostic trace: input frame timestamps/hashes, visual observation, exact reasoner context including retrieved examples, raw decision, available output-token counts, stage timing, and history-write status. Normal metrics still exclude text. The replay persists these traces locally. Trace token counts can be unavailable on a runtime; a stop reason is not fabricated. No image/audio recording has been introduced.

The original replay_results.jsonl and REPORT.md are preserved. replay_v2.py writes to focused_v2/. Its selection has 47 validation-only examples, up to four per dataset/label combination, selected by stable hash, not by model success. All six datasets are represented. Both RAG settings produce 94 runs. The new replay does not make the old additional caption inference call. comparison.json compares exactly matching samples against the original baseline. Several components change together, so this is an integrated improvement experiment, not attribution to one component.

## Run

Stop the live app server to release model memory, then double-click ../Run-Focused-Safety-Test.command. It uses local models, prevents idle sleep, resumes completed cases, and performs no speech playback or external alerts. Afterward restart the normal app and refresh the page.

## Verification

153 Python tests pass, including shared-observer persistence and two-call replay integration. 218 monitor-core checks and 79 simulated UI checks pass, including dense temporal selection, overdue reservation during pending speech, and barge-in preserving safety inference.

GPU execution from the connected automation process failed with `No Metal device available`. A native Terminal run is required. No improved recall or live latency result has been established yet.

## Limits and live acceptance checks

Scheduling reserves the next idle worker; it is not preemptive GPU scheduling or a hard real-time guarantee. A running model job can still delay a review. Browser frame capture depends on browser scheduling and device availability. Increased sampling has a memory/compute tradeoff to measure. Frame sequences outside the rolling selection can still be missed. Unified visual memory includes explicitly marked uncertain interpretations, not verified facts.

Check live behavior with ordinary sitting/bending, safe simulated posture changes, conversation during monitoring, interruption during model output, and verbal okay/help/ambiguous/no-response outcomes. Verify spoken check-ins and incident transitions, as replay does not exercise real audio/UI delivery. Do not perform dangerous fall simulations.

Review recall, false interventions, per-stage time, and trace completeness before adopting more changes. Do not interpret original dataset labels as automatic emergency labels. Keep independent evaluation separate from this validation tuning cycle.
