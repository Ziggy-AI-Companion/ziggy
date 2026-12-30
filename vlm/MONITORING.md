# Continuous monitoring and memory experiment

Restart the normal Mac Terminal server with Control-C, then `bash launch.command`. Reload http://127.0.0.1:8765 and load your chosen VLM. Existing downloaded weights are reused. This ChatGPT execution context cannot run Metal inference; the complete live experiment must run in the normal Terminal server.

## What runs together

Camera preview and a bounded sampled-frame buffer continue while you converse. The Python GPU worker runs one MLX operation at a time. Confirmed speech in an automatic audio turn cancels background generation at its next cancellation point; periodic visual inference remains paused through recording/transcription, then the question is prioritized. Capture continues during the reply. This is parallel capture with interleaved inference, not simultaneous ASR/VLM kernels.

Each visual pass compares the last successfully analyzed frame with the newest frame when both are recent. Partial and completed descriptions appear below the preview, with a separate update status. The timestamped observation timeline is available in the bottom settings. In Automatic mode, the same VLM decides whether to answer directly or request a current image/history. A private one-token routing pass, constrained to five allowed choices, precedes the answering pass. Historical/comparison routes generate a self-contained query and can combine a current image with earlier captions. Conversational replies are fully validated before display/speech; background descriptions still stream. A tool request supplies a fresh permitted frame or up to eight saved timestamped descriptions before the answer. Text-detail requests use up to 1280 pixels. No historical images are attached. The route is displayed above the conversation; Settings provides a manual override. These are sampled observations, not complete video recall.

## Start a session

1. Select and load a model at the top.
2. Click **Start video monitoring**. Starting video requests camera access only.
3. Click **Start audio conversation** and speak. A 0.9-second pause after enough speech sends the question automatically. No Finish talking button or activation phrase is required. The main button remains **Stop audio conversation** throughout the session.
4. A local transcript becomes the question automatically unless automatic sending is disabled in settings. The reply appears in the conversation and is spoken with the selected macOS voice.
5. **Stop audio conversation** ends the session and interrupts an audio/reply turn while video monitoring stays enabled. **Stop video monitoring** closes the camera and clears its frame buffer; it leaves an independent audio turn running without camera context. Models remain resident.
6. Use the collapsed **Settings, experiments & memory** panel for camera/microphone selection, voice/language, recent observations and memory experiments. Keep one control tab open: the inference service exposes one shared latest-job state.

The microphone remains open during playback. About 200 ms of sustained speech cancels playback and queued generation, retains the beginning of your utterance and transcribes it after your pause. Idle listening has no timeout. Speaker echo can cause false interrupts: browser echo cancellation is requested and the interruption threshold multiplier is adjustable; physical Desk Pro validation remains necessary.

The default is an explicitly started, automatic-turn audio session; continuous ambient microphone listening is not exposed in the simplified UI. Its earlier experimental implementation remains in the source. First ASR use may download the pinned Whisper model. New conversation clears dialogue but leaves the local 24-hour visual history intact. Delete saved visual history is a separate Settings action.

## Bounded storage in RAM

| Component | Bound |
|---|---|
| Video samples | 640-pixel longest edge, 1 fps, 15/30/60-second retention; at most 60 frames and 8 MiB of estimated JPEG string payload |
| Previous analyzed frame | One reference for the next background comparison; normally shares storage with the video buffer |
| Grayscale motion frames | 160 × 90 bytes per retained video sample; reported in video payload |
| Per-turn audio | At most 20 seconds of mono Float32 capture; released after submission; temporary resampling/encoding copies are additional |
| Legacy continuous audio implementation | Not activated by the simplified controls; its ring/gate/clip bounds apply only if explicitly enabled in code |
| Waiting speech clips | At most two; oldest dropped on overflow, clips expire after 20 seconds |
| Local visual history | SQLite on disk, rolling 24 hours, successful uncancelled background descriptions only, maximum 1000 characters per record; expired entries removed every minute while running and on next startup/access |
| Retrieved visual context | At most eight descriptions of up to 750 characters each; CPU keyword/time search with a query supplied by the same VLM; no second model loaded |
| Observation timeline (browser cache) | At most 80 entries, five minutes and 64 KiB of estimated text payload |
| Conversation context | At most four complete exchanges / 8000 characters |
| Visible chat | At most 32 bubbles |
| Memory samples | At most 900 numeric rows, sampled approximately every two seconds; six saved snapshots |

No raw media or conversation content is written to application logs. The latest result remains in server RAM until replaced/stopped. The audio ring is bounded in-memory retention, not a saved recording or retrievable sound archive. The app does not control OS swap or browser internals.

## Measure memory fairly

Use the same model throughout the first experiment. Keep the control tab open, use similar scene framing, and avoid unrelated workload changes. Open **Settings, experiments & memory** at the bottom.

| Stage | Procedure |
|---|---|
| VLM only | Load the model, perform one image inference, wait for ready. If Whisper was used earlier, use Release ASR memory while stopped. Choose VLM only and Capture snapshot. |
| Video monitoring | Start video-only monitoring. Let it run for about a minute; capture a snapshot with the corresponding stage label. |
| Video + microphone | Start audio conversation while video monitoring runs. Capture a snapshot during recording, then finish the turn to load Whisper and capture another after the reply. Microphone capture alone does not load Whisper. |
| Monitoring + conversation | Start audio conversation, pause to submit and ask follow-up questions after playback. Capture a snapshot after a reply and watch the operation peak. |
| Stopped / models resident | Stop monitoring. Capture a snapshot after buffers clear. Whisper and VLM remain loaded, so this is not equivalent to VLM-only. |
| ASR released | With all work stopped, click Release ASR memory. Capture another snapshot. This releases the cached Whisper model and clears free Metal allocations; it does not unload the VLM. |

Use **Export numeric CSV** to retain the time series from this tab. It contains stage labels and numeric resource/counter data, not transcripts, images or prompts. The stage selector is a label for the experiment, not a control that changes the workload.

## Interpret the dashboard

- **Python RSS** is the Python process's resident memory. It excludes the Chrome process and the native speech service. RSS is not the complete macOS memory footprint attributed by Activity Monitor.
- **MLX active** is memory actively allocated through MLX, including resident VLM and Whisper weights plus current tensors. It does not distinguish model components internally.
- **MLX cache** is free allocation memory retained by MLX for reuse. A higher cache after activity is not by itself an active-memory leak.
- **MLX operation peak** is peak MLX allocation since the current/latest model operation started. It includes resident allocations already present at that point. MLX samples are read on the inference worker during/after operations; the dashboard shows their age and can lag during long prefill or transcription.
- **Mac available / swap** are system-wide values and include other applications. Restricted environments may not expose them.
- **Browser buffer payloads** estimate retained frame strings, grayscale arrays, audio arrays and context text. They exclude camera decoder surfaces, browser/network overhead, in-flight copies and JS bookkeeping. Chrome's optional reported JS heap is separate and not a complete browser footprint.
- Apple unified memory is shared: **do not add Python RSS and MLX allocations into a total**. Use each metric's before/after change and compare system behavior. Neither this dashboard nor a single snapshot establishes absence of leaks; look for sustained growth after bounded buffers have filled.

Validation completed in the development session: 19 API/markup tests, bounded idle-capture/endpoint checks, and simulated persistent-session/voice-routing/interruption checks, and visual browser inspection of the simplified screen. Continuous monitoring with both real models resident and spoken replies still requires the normal Terminal hardware run. No combined-memory result has been invented or inferred from the earlier VLM-only measurements.

Latency update: active status polling is 100 ms; complete sentences play before full generation completes. One recent camera frame is now the question default, with the three-frame option retained. Background VLM analysis continues during idle listening and yields when speech is confirmed; camera capture and buffering continue. First-speech timing is request/launch timing, not a measurement of audible sound at the Desk Pro. See LATENCY.md.
