# November 13 local follow-up

All work remains on `November-13th`. Main and the original application are unchanged.

## Fall investigation

The four selected misses are GMD Subject 2 Falls 20, 15 and 23, and OmniFall
`fall_yo_194`. Their saved sampled frames include the descent and floor aftermath.
The prior v9 model chose `monitor`; the safety controller did not suppress those
decisions. Restoring the old prompt alone did not reliably recover the cases.

There is also a baseline scoring issue. The earlier local v4 credited alarms whose
captions belonged to other scenes, including a bedroom description on the outdoor
OmniFall clip. A clip-level alarm is insufficient proof of recognizing that fall.
Do not use those old raw counts as audited recall or as the main/nightly baseline.

The candidate asks Cosmos for explicit `person_down` and `loss_of_support` facts
before its action. A true fact establishes a minimum check-in response; a newly
reported loss of support bypasses continuation suppression. This is a general rule,
with no clip names, expected labels, dataset examples, or user schedule in inference.
It retains the capture cadence, one-frame overlap and one Cosmos
pass. The final queue can consume up to twelve pending samples without waiting to fill a batch or dropping frames. Qwen remains responsible for conversation and spoken-response interpretation.

`investigate.py` compares prompts on identical saved bundles. `retest.py` freezes
the runtime and replays four missed falls plus four non-falls with the original
60-second gaps. `continuous.py` uses the previous continuous-room protocol: a
normal-lean warmup and six repetitions of one recorded fall, with no gaps between
repetitions. It is not six independent test cases. All GPU scripts share a lock.
Generated evidence remains in ignored `results/`; no private frames are committed.

## Local profile and reminders

The optional **Get to know me** interview uses local Qwen to extract a preferred
name, wake/sleep times and daily medication reminder labels/times. The existing
microphone, local transcription and macOS speech handle audio. Questions and final
readback are deterministic; no profile or schedule is saved before confirmation.
The editable form provides the same confirmed save and a local delete action.

Profile and delivery records live in ignored `vlm/data/care-profile.json`, mode 0600.
They are never attached to Gemini requests. Qwen receives the local profile as data.
The preferred name is added to safety speech after the decision; it cannot alter
whether Cosmos triggers a check-in. Sleep times do not disable safety monitoring.

Reminders are daily, timezone-specific and delivered only while a browser app polls.
No background system agent is installed. Each date/name/time occurrence is recorded
before display, preventing duplicate reminders across tabs/restarts/DST folds.
Closing the app does not produce a later barrage. Dismissal records dismissal, never
medication ingestion. Speech failure leaves the reminder visible. Safety takes
priority; profile setup pauses and a generic profile “yes” cannot clear an alarm.

## Gemini fallback

The user explicitly authorized API costs after the initial no-payment restriction.
The local configuration is `vlm/data/gemini-config.json`, mode 0600 and ignored by Git.
Do not put a key in code, command examples, logs, test evidence or committed files.

Qwen requests fallback when it cannot reliably answer a public factual question.
A local privacy check and separate constrained Qwen decision gate the request.
The payload contains only the current question and a fixed system instruction:
no conversation history, profile, observations, camera frames or microphone audio.
Private/visual/health questions stay local. Cloud responses are labeled Gemini.

Requests use `gemini-3.5-flash-lite`, up to 512 output tokens, a 20-second network
timeout and a persistent 50-request daily cap (UTC). The cap is not a dollar budget.
Search grounding is available for current questions and may incur search charges.
There are no automatic retries. The network worker is separate from the Metal
worker, so waiting for Google cannot hold the GPU queue. New questions and voice
interruptions discard stale cloud responses; safety announcements take priority.

The original model selection (`gemini-2.5-flash-lite`) returned 404 for this account;
Google's response directed new users to 3.5 Flash-Lite. A live 3.5 request succeeded.
Official references: https://ai.google.dev/gemini-api/docs/billing and
https://ai.google.dev/gemini-api/docs/pricing .

## Checks

Use the existing `vlm/.venv/bin/python`. No dependencies were installed or changed.
`tests/test_followup.py` covers profile confirmation, persistence/deletion, invalid
times, reminder deduplication and safety priority, explicit visual-fact handling,
minimal cloud payloads, disabled fallback, errors and the persisted request cap.
`tests/test_care_ui.js` checks interview routing and stale cloud-answer cancellation.
`feature_smoke.py` exercises actual local Qwen with a synthetic temporary profile
and mock cloud transport; the separate Gemini smoke result records the real API test.

## Results (completed locally)

- Eight-file development screen: four missed falls now have positive fall-aligned
  reviews (previous v9: zero of these four). All four produced check-ins, but some
  first signals preceded the actual fall; do not interpret clip-start timing as
  fall-onset latency. Non-fall controls triggered in 3/4 cases, up from 1/4 on v9.
- Continuous replay, final twelve-frame-cap build: 6/6 repetitions triggered,
  compared with 5/6 on v9. No off-event or duplicate incidents; all 6 prerecorded
  spoken reassurances cleared their incidents; zero review errors.
- Reviewed-frame age: median 6.156 -> 5.387 seconds, p95 9.017 -> 6.393,
  ending lag 7.564 -> 5.181. These are video processing timings, not acoustic onset.
- The first twelve-frame trial failed on Python-cased booleans. The parser now
  normalizes only bare True/False tokens, preserving quoted text and strict action
  validation. The failed run is retained separately and excluded from final scores.
- Actual Qwen interview saved the synthetic confirmed name, wake/sleep times and
  reminder. A synthetic spoken wake-time answer passed real local ASR and Qwen.
  A public-news question requested the mock cloud transport; the profile question
  stayed local and returned the saved time. A separate live Gemini call succeeded.
- 16 targeted Python tests, 224 queue/browser checks and 7 profile UI checks pass.
  Full Python suite: 181 passed, 24 pre-existing failures, no new failing names
  relative to v9 (one old markup assertion was updated for the actual scripts).
  The older browser-flow suite has the same pre-existing RAG expectation failure.

The eight-file screen used a ten-frame cap but never submitted more than eight
usable images in a review. Final capacity/parser changes were tested continuously;
the four clips were not replayed again after those changes. All original recorded
screen outputs remain valid under the final parser. No full-dataset accuracy claim
is supported. The detector remains experimental because false alarms increased.
No merge or push was performed.

See ignored `results/comparison.html` and `results/comparison.json` for the local
comparison, individual evidence, rejected-trial note and scope limitations.
