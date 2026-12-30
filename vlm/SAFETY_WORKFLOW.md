# Local safety workflow — current revision, October 31, 2026

## Reasoning and execution

The selected vision model describes actions, changes and concrete safety concerns across up to
eight frames spanning twelve seconds. Its prompt is open-ended: falls, violence, fire and smoke
are examples rather than an exhaustive taxonomy. It distinguishes observation, interpretation,
benign alternatives and visibility limitations. No fixed posture combination is required.

The selected conversation model receives this visual description plus up to six local captions
from the preceding 90 seconds, current incident context and the three latest response records.
It selects monitor, check_in, alert or view_uncertain, supplies brief evidence and a check-in
question. Earlier model captions are explicitly fallible evidence, not instructions or truth.
This replaces the former posture gates and second-VLM agreement requirement. The LLM has no
access to unseen pixels: missed visual details remain a failure mode.

Python validates the action schema and executes the local incident workflow. It does not
classify hazards from keywords or posture enums. Existing incident timers, bounded duplicate
suppression, spoken response handling, and local-only execution remain. The internal legacy
verdict name 'fall' maps to the reasoner's alert action for any concern, not just falls.

A possible concern starts an amber spoken check-in. An alert starts red and also checks in.
Reassurance resolves the incident with a retained response record. Help or unresolved silence
produces a red emergency-call simulation; no external contact or actual call occurs. Microphone
conversation must be enabled for spoken replies. Buttons remain optional. Timers depend on
tracked speech delivery, with fallback escalation if playback cannot be confirmed.

## Retrieval and cost

Recent-history retrieval is a small temporal RAG layer using local SQLite; no vector model,
cloud API or external dataset is added. It selects by time because recent scene continuity is
needed, without requiring a correct hazard keyword first. Failed retrieval is reported to the
reasoner, which can still assess current evidence. Metrics include memory count, retrieval
latency, reasoning latency and action, without logging the full prompt/media.

Each review now uses one VLM pass plus one text-only LLM pass. Actual additional latency must
be measured on the native Mac. Both use the existing serial GPU worker and loaded role models.
Conversation interruption can leave gaps; health reports overdue or failed reviews.

Dataset-example RAG is not enabled. A sound evaluation would use human-verified descriptions
or representative frames from both hazards and confusable normal activities. Select reference
clips from a training partition, and evaluate on separate clips/subjects/cameras to prevent
leakage. Compare recall, false check-ins per hour, alert precision, latency and resource usage.
Model-generated benchmark captions are not independently verified ground truth.

## Memory, privacy and validation

Action memory uses up to eight frames over four seconds and 160 output tokens, with actions
before stationary object locations. Captions persist locally for 24 hours; raw video/audio is
not archived. Temporal follow-ups retrieve nearby chronological observations. Missing action
evidence must be reported as unrecorded, not proof that the action did not occur.

The latest interpreted safety assessment is exposed in the UI. The local incident log retains
at most 100 entries, including response source and safety transcripts. Active timers do not
resume after restart. This prototype requires the browser/camera and server to remain active.

140 Python tests and 284 JavaScript checks passed for this revision. They validate orchestration,
role use, temporal retrieval, schema handling, cancellation and response execution with controlled
model outputs. They do not establish real-world recall, false-alarm rate or live speech quality.

Restart the native server using launch.command, refresh the browser and reload models to activate
protocol 6. Validate normal seated activity and safe prerecorded event sequences, then test spoken
reassurance, help, silence and interruption. Do not stage dangerous falls or hazards.

## Switchable dataset-example RAG (supersedes earlier not-enabled status)

The experimental UI switch is now implemented, default off. Twenty-four provenance-bearing
reference cards cover all six local dataset sources, with positive and negative examples.
Descriptions are assistant-reviewed from sampled media, not human-adjudicated. Up to four relevant
text references enter the LLM reasoner, not the VLM's visual pass. No additional model/API call is
made. Reference IDs, catalogue fingerprint and retrieval/reasoning timings are logged.
See safety_evaluation/README.md for the full isolated replay, split limitations and current Metal
execution blocker. The new app protocol is 8; restart the server and refresh the page.
