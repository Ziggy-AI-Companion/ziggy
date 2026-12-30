# Automatic conversation and latency

Start audio conversation once. Speak, then pause for roughly 0.9 seconds; the turn submits automatically. Conversation drafts are validated in full before text and sentence playback begin; background descriptions still stream. Automatic turns now include a short private routing pass before the answer, so latency must be remeasured after this reliability change. The microphone remains open during playback for interruption detection. Stop audio conversation stops listening, discards queued speech and cancels work; video capture stays enabled. Idle listening has no timeout; individual submitted speech segments remain bounded at 20 seconds.

The bottom settings panel exposes pause duration (0.5–2 seconds), audio-level threshold and input language. This is an RMS speech-activity detector, not semantic sentence-completion understanding. It can end a turn during a thinking pause or remain open in noise. Brief clicks alone do not qualify as speech. Known input language can avoid Whisper's language-detection pass; automatic multilingual detection is retained as the default.

## Where the delay came from

Read-only baseline inspection found these four earlier 32B conversation samples, all with three 640×360 images. They are examples rather than a controlled benchmark.

| Sample | First token (s) | Full generation (s) | Output tokens |
|---|---:|---:|---:|
| 1 | 2.32 | 3.38 | 31 |
| 2 | 2.66 | 3.72 | 31 |
| 3 | 2.86 | 12.17 | 256 |
| 4 | 3.86 | 6.04 | 61 |

Four recent local ASR durations ranged from 0.09 to 1.10 seconds for different recordings. The old UI polled at 500 ms at each result handoff and started TTS only after the whole answer completed. macOS voice startup and audio-device buffering add delay not captured by model metrics.

Available RAM avoids memory pressure but does not remove image encoding, prompt prefill or sequential token decoding. Low aggregate CPU/GPU utilization alone does not prove that an operation can run faster. Adding concurrent model workers would not remove these dependencies and could compete for unified-memory bandwidth.

## Changes

- Endpoint: 0.9-second default, adjustable; trim initial waiting and most ending silence before local ASR.
- Handoffs: 100 ms active polling instead of 500 ms; 100 ms worker-idle checks.
- Output: dispatch complete sentences as tokens arrive, queue remaining sentences, wait for the current local voice process to finish before the next chunk. A short final answer without punctuation still plays when complete. Sentence chunks may introduce small prosody gaps because each uses a separate macOS say process.
- Vision: questions use the latest buffered frame by default; up to three recent frames remain selectable for temporal context. All recent textual observations remain available within existing limits. One image reduces visual context as well as computation; it is not equivalent to three-image reasoning.
- Timing: show configured endpoint delay, server ASR duration, first text after endpoint, and first speech-request acknowledgement after endpoint. Speech requested is not audible-onset timing. None of these times are a promise of zero latency.

## Test on hardware

Restart the normal Terminal server and refresh the control page. Load the same VLM and use the same short question, scene, voice and language for several warm turns. Compare first text, speech-request time, server first-token time and total generation. Keep the one-frame setting fixed; then separately compare three frames or the 7B model. Use spoken output recordings or a local loopback tool if precise audible-onset latency is needed; the prototype does not record the speaker output.

Validation covers Python API/markup behavior and simulated JavaScript speech, cancellation, queueing and session rearming. This ChatGPT shell cannot run Metal, so no improved live latency number has been claimed. No new model, cloud service or media logging was added.

Update: Output voice now defaults to automatic language routing. ASR returns detected language metadata, response language has its own setting, and a manual voice remains an explicit override. Continuous mic capture replaces per-turn reopening; sustained speech cancels native speech and queued generation immediately while the GPU stops at its next cancellation point. Physical echo rejection and audible latency need a normal-Terminal Desk Pro test.
