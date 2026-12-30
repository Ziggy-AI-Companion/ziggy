# Visual recall and latency review — October 22, 2026

## What the evidence establishes

The screenshot shows a lost-phone question answered from a current image, followed by a history answer reciting an ISO timestamp. Saved captions around 4:24 PM Pacific describe holding the phone, but do not establish placing it on the vase. Some captions are cut off after clothing descriptions and conflicting phone-case descriptions. Those records cannot substantiate a definite placement answer, even though the user reports performing the action in front of the camera.

Recent 32B metrics showed current-image answers around 4.9 seconds and history/comparison answers around 6.5–8.4 seconds. Context preparation took approximately 2.5–3.3 seconds on the latter turns. These are backend turn times, not full microphone-to-audible-response latency. Output ran around 27–28 tokens/second. Free memory does not eliminate sequential inference passes or token generation.

Prior requirements remain: one local VLM, model-directed routing, ordinary questions without images, 24-hour text history, conversation priority and interruptible multilingual speech. No weights were fine-tuned and no additional model was installed.

## Four distinct failure points

1. **Sampling:** capture continues, but inference is periodic and yields to conversation. Images have a short bounded RAM lifetime. A placement between analysed samples may never be interpreted.
2. **Observation writing:** the old comparison prompt encouraged verbose similarity reports. Objects and supporting surfaces could be omitted or truncated.
3. **Retrieval:** a day of stored text is not a day of context in every request. Keyword retrieval selects eight observations. Repeated newer captions could displace a brief intermediate location.
4. **Answering:** routing could select only a current image for a lost-object request. The answer could conflate current position with movement history or repeat machine timestamps.

Silent microphone listening does not itself stop monitoring: isMicActive denotes a detected utterance or microphone startup. Monitoring yields during speech, transcription, conversation inference and reply playback. This reduces contention but creates observation gaps. It is not continuous event coverage.

## Design options evaluated

| Option | Benefit | Decision / cost |
|---|---|---|
| Stronger answer prompt alone | Better brevity and uncertainty | Insufficient for missing observations; implemented as one part of the correction. |
| Separate observation and conversation policies | Saves useful object locations first | Implemented; live compliance remains to be tested. |
| Weight fine-tuning / adapters | Could improve camera-specific recognition with labelled examples | Defer until failures form an evaluation set. Cannot repair sampling or retrieval. |
| Second model | Could isolate conversational and monitoring jobs | Defer; GPU bandwidth remains shared and added orchestration needs measurement. |
| Embeddings / semantic reranking | Better descriptive-query recall | Defer; adds runtime/residency and needs an evidence-quality benchmark. Search remains lexical. |
| Object detection and tracking | Better identity continuity and motion proposals | Later experiment. Detection alone cannot establish placement on a particular surface. |
| Longer persistent video/image retention | Enables replay of events omitted from captions | Not enabled; changes text-only persistence and privacy/disk requirements. |
| Sentence streaming | Earlier first audio | Defer: prior control leaks made unvalidated speech unreliable. Complete-answer validation remains. |

## Changes implemented

### Observation path

A dedicated system policy asks for portable objects and supporting surfaces first, then directly visible pickup, placement or location changes. It requests at most 55 words and excludes clothing, timestamps and generic similarity commentary. Static views still record current object locations. Disappearance is not interpreted as a known destination.

Monitoring frames use up to a 960-pixel longest edge instead of 640 for small background objects. Static samples use one image; a prior image is included when measured motion exceeds the configured threshold. Two 960-pixel images may cost more than the old two 640-pixel images. This is an explicit accuracy/latency tradeoff, not a measured speedup. No full event replay or object tracking is claimed.

### Retrieval and routing

The same VLM still chooses five constrained routing tokens. Lost-object examples now choose history plus a current image; explicit current-visibility questions choose an image, and last-seen questions choose history. These examples guide the model; they do not guarantee correct semantic routing.

After model routing chooses history/comparison, a supported explicitly named object reuses the original question as its query. This preserves time qualifiers and removes one generation pass. Pronouns, unknown object names and ambiguous questions retain model-based resolution, with a shorter output budget. Lexical object recognition optimizes the query only; it does not choose the route.

Retrieval preserves temporal endpoints and deduplicates normalized captions before selecting the remaining observations. A bounded 64-candidate distinct pool returns at most eight captions. This protects intermediate locations against exact repeated captions. Near-duplicates, more than eight relevant changes, ambiguous objects and incomplete descriptions remain limitations. Captions are not verified tracking facts.

### Answers and local times

Answers should lead with the newest explicit supported location. They distinguish current visibility, last-known location and evidence of movement. Earlier assistant statements are not independent observations. Differing locations can support a change without identifying who moved the object.

The browser supplies its IANA time zone. Python labels evidence as, for example, “today at 4:24 PM PDT” before prompting. Accidental ISO timestamps in replies are converted before display and speech, and markdown emphasis is removed, without another inference pass. Language and time zone remain independent. Direct API callers default to UTC unless they provide a zone.

Answer repair now receives the actual validation failure. Numeric metrics identify query source and query-generation time; they do not add conversation or media contents to logs.

## Verification

71 Python tests and 263 JavaScript checks pass. New regressions cover an intermediate phone-on-vase caption surviving duplicate desk captions, two-pass named-object lookup/comparison, pronoun fallback, local time and DST, invalid zones and the separate monitoring policy. Inference is mocked: these checks establish data flow and constraints, not real recognition or Metal speed.

The running server was not terminated. Restart it and refresh the browser to load backend and frontend edits. Existing observations remain unchanged; missing events are not reconstructed as fictional memories.

## Live acceptance test

1. Hold the phone clearly, place it on the vase, and wait for a new observation. Check that the caption records the phone and surface. If it does not, investigate capture, occlusion and recognition before retrieval.
2. Ask “Where is my phone?” Expect history plus the current image and a short supported location. A failed current detection must not erase an earlier supported location.
3. Ask “When did you last see it?” Expect a local time and pronoun resolution. If only holding was captured, a suitable answer is “I last saw it in your hand today at 4:24 PM; I didn't capture where you put it.”
4. Record the pillow on the vase, then on the chair. Ask whether it moved. Expect the two locations to be compared without inventing a mover. Also test movement between samples to check uncertainty.
5. Compare five repetitions per model with the same scene and questions. Inspect route, observation count, model passes, query-generation time and total time. Compare medians and slowest turns. Measure first audible response separately from backend latency.

If placements are still routinely missed, improve temporal sampling or experiment with bounded visual replay/tracking. More answer-prompt instructions cannot recover absent evidence.
