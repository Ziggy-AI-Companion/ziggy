# Dataset-example RAG and app replay

## What is ready

In the app, expand **Test safety workflow** and toggle **Dataset-example RAG (experimental)**.
Off is the default on server restart. The setting applies to the next review; a review already
running completes with the setting it started with. Recent-history retrieval stays on in both modes.
The catalogue contains 24 reference descriptions from all six locally available relevant sources:
URFD, GMDCSA24, FIRESENSE, D-Fire, Bus Violence and OmniFall Synthetic. Labels/provenance,
source URLs, licenses, original split and media hashes are retained in ../dataset_examples.json.
Descriptions were reviewed by the assistant using six sampled frames (one for image samples),
not independently human-adjudicated. Ambiguous examples explicitly say so. They are not verified
medical facts. Synthetic references are marked as synthetic.

Retrieval is local, lexical and bounded to four cards, pairing relevant positive and negative
examples. It adds no model call. Cards enter only the text reasoner's prompt after VLM observation;
this does not teach the VLM new visual features. The reasoner is instructed that references are
not evidence of events in the current room. Metrics record on/off, card IDs, catalogue fingerprint,
retrieval time, reasoner time and action. The benefit and added prompt latency remain unmeasured.

## Full comparison

Stop the live app server to release its model memory. Double-click ../Run-Safety-Replay.command
in Finder (or run it from native Terminal). This loads the existing Cosmos 7B and Qwen3.5 9B locally,
then replays all 2,727 local entries with RAG off and on: 1,874 videos plus 853 images. No model
or dataset downloads, live camera/microphone access, speech playback or real alerts are performed.
The command uses the existing pinned virtual environment. It does not run uv sync.

It imports the app's actual safety_worker and analyze_worker with isolated temporary history and
incident state. Video windows advance by four seconds, contain up to eight chronological frames
from the past twelve seconds, and never use future frames. Short clips receive a final window.
Action memory uses up to eight frames from the past four seconds. The preceding captions enter
later safety windows. Images are a separately reported static supplement. This is accelerated
causal offline replay, not a test of browser scheduling, live device latency or continuous audio.

Results are appended after every clip/mode to replay_results.jsonl. Rerunning resumes completed
successes for the same source-code/model-registry/catalogue/manifest fingerprint. Failed cases
are retried; the newest attempt is used for summaries. Control-C stops the runner. progress.json
tracks progress; summary.json and REPORT.md are regenerated after each result.

## Honest scoring and tuning

The 24 reference media hashes are excluded from generalization results and reported separately
as reference_diagnostic. Remaining entries are deterministically assigned 552 validation and
2,151 heldout cases using source/event identifiers where available. Same-subject, same-scene or
synchronized-view overlap can remain; this is NOT independently validated subject-disjoint testing.
These datasets were also used in earlier exploratory experiments, so do not claim a pristine
external validation set. A future external test set is needed for deployment claims.

Tune using validation only, freeze code/catalogue, then run heldout once for final comparison.
If heldout failures influence further changes, that set becomes development data and a new heldout
set is needed. Running all entries is available, but repeatedly optimizing on all results cannot
establish an unbiased near-100% claim.

Per-source/partition/mode summaries report check-in-or-alert recall, precision, accuracy, red-alert
recall, false-positive clips, negative-video hours, mean worker latency and processing failures.
Unknown decisions are not counted as positive. Decode/inference failures are listed separately,
not quietly counted as correct negatives. Whole-clip labels do not provide exact event onset:
first-detection time can be inspected but is not a validated time-to-event metric. Non-fall labels
can include deliberate lying down that correctly merits a check-in under the user's policy.
Bus Violence labels include theft, not only hitting. D-Fire labels indicate visible fire/smoke,
not necessarily an emergency. No single aggregate number resolves these policy mismatches.

## Current execution limitation

The connected automation process failed importing MLX with "No Metal device available".
The runner records that failure in run_blocker.json. No new GPU accuracy result has been claimed.
Native Terminal is required to start this evaluation. Automated software tests and the media
inventory/decode audit are separate from model-quality evaluation.

After the comparison is reviewed, clean up replay intermediates and unneeded dataset downloads.
Do not delete model weights, original benchmark results or private app history automatically.
