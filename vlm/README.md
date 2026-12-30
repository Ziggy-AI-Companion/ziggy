# VLM Lab — swappable local model roles

A local Python harness with a Cosmos Reason1 7B video observer and Qwen3.5 9B conversation model. Models are independently swappable, with the original single-model path available for comparison. See [ROLE_ARCHITECTURE.md](ROLE_ARCHITECTURE.md) for the implemented architecture, scheduling, limitations, and validation steps.

For continuous monitoring with conversation and live memory measurements, see [MONITORING.md](MONITORING.md). Restart the Python server and refresh the page after this update.

## Start on this Mac

From the root of the original project, run the following commands.

```bash
cd ./vlm
bash launch.command
```

Then open **http://127.0.0.1:8765** in Chrome. Leave Terminal running; Control-C stops the server. The launcher checks Metal before starting. If port 8765 is occupied by the server started in ChatGPT, stop that instance before starting this one. Do not disable macOS protections to resolve a Metal error.

1. Keep **Dedicated vision + conversation**, select Cosmos and Qwen3.5 9B, and click **Load model setup**. Wait for `ready`; missing weights download automatically. Use **Single-model comparison** to return to the previous architecture.
2. Click **Start video monitoring**. The live preview and **Live video description** appear together. The button changes to **Stop video monitoring**.
3. Click **Start audio conversation** and speak. About 0.9 seconds of silence after speech submits the turn automatically. Replies begin sentence by sentence. The microphone remains open so sustained speech interrupts playback and cancels queued reply text. Click **Stop audio conversation** to end the session. Audio conversation also works without video.
4. Video capture and periodic analysis continue during idle listening; VLM analysis yields to an actual spoken turn. **Stop audio conversation** ends listening and cancels the audio/reply without stopping video.
5. Open **Settings, experiments & memory** at the bottom for Desk Pro device selection, input language, macOS output voice, sampling experiments and memory snapshots. Choose Desk Pro under macOS System Settings → Sound → Output to hear it there.

The default workflow uses automatic turn endings during an explicitly started audio session. Starting video does not request microphone access or require an activation phrase.
## Conversation

Start once and take turns naturally. The microphone remains open until Stop audio conversation, tab closure or device disconnection. Whisper runs locally; first use may download the pinned small speech model (about 0.5 GB). Idle listening never times out. Each submitted speech segment remains capped at 20 seconds, with bounded pre-roll while idle. The adjustable audio-level detector is lightweight and can be confused by background noise. Increase Pause before sending if natural thinking pauses cut off your questions. Questions include recent camera context while monitoring is enabled, plus up to four recent exchanges. New conversation, language selection and speech options are in the bottom settings panel. An installed macOS voice does not guarantee model fluency in that language.

## Model-directed routing and 24-hour recall

Automatic turns use a private routing pass through the same loaded Qwen VLM. Its decoder is constrained with a native MLX logits processor to one of five single-token choices: answer, current image, current text-detail image, history, or comparison. The model selects the choice; code masks invalid output tokens. No routing JSON is generated or parsed. Both installed Qwen2.5-VL tokenizers encode these choices as single tokens. The browser performs no intent routing. Every normal automatic turn then has an answering pass through the same model. Ordinary questions need no images or history search; visual questions get a fresh permitted image, and historical questions get at most eight timestamped descriptions. Change/movement questions can request a bounded bundle containing both current view and historical descriptions. No second model is loaded.

The harness reserves the job during context preparation and enforces camera permission, fresh capture timestamps, 24-hour history bounds, one bounded context bundle per turn and cancellation. A pending camera request times out after 15 seconds. The model can request `detail=text` for label/logo reading; the browser captures the whole frame at up to 1280 pixels on its longest edge without upscaling, instead of relying on the smaller background-monitoring samples. Normal camera questions retain the resolution selected in Settings.

The entire conversational draft is validated BEFORE publication or TTS. A draft containing a late standalone CURRENT request is withheld; if no tool was used, the explicit model request can be fulfilled once. Repeated requests after a tool, deferred statements such as “let me check”, malformed control data and camera claims without an image trigger at most one answering repair. Persistent failure gives a plain error. Old standalone action labels are removed from assistant history before model input. This is bounded application validation, not a guarantee against all hallucinations or native grammar-constrained function calling.

This deliberately trades some latency for correct tool execution and preventing private control syntax from being spoken. Ordinary turns have a one-token routing pass plus an answering pass. History/comparison turns additionally generate a short self-contained search query to resolve references from dialogue; this query is plain text and requires no fragile JSON parsing. Validated conversational text appears once the answer is complete; sentence-by-sentence macOS playback begins then. Background monitoring descriptions still stream. Numeric metrics record `model_passes`, `routing_ms`, `model_first_token_ms`, user-visible `ttft_ms`, `answer_repairs`, `routing_constrained`, `protocol_retries` and total time. Mask behavior has been checked against CPU test logits and both cached Qwen tokenizers. The installed MLX-VLM source forwards logits processors into generation. Live Metal routing quality and latency still need a post-restart run; no new live GPU benchmark is claimed.

Explicit Question context overrides remain in Settings. Keep Automatic selected to test model-directed routing. Keep one control tab open. Conversation retains priority over monitoring while camera capture continues, and live GPU operations may finish before cancellation takes effect.

History is sampled local text in `data/visual-history.sqlite3`, retained for a rolling 24 hours and expired every minute while the server runs and on startup/access. Raw images remain in short RAM buffers, not a 24-hour archive. New conversation does not erase saved visual history. Search still uses CPU keywords and relative-time ranges with a model-generated self-contained query; it is not embedding-based semantic search.

## Change and movement questions

A current image supports a current location, not a claim that an object has or has not moved. The model can request a comparison bundle of past captions plus the current frame. Historical retrieval preserves the earliest and latest relevant matches rather than returning only repetitive recent captions. It remains sampled, incomplete evidence. A location difference may support “its location appears to have changed”; it does not identify who moved the object. “It hasn't been moved” is withheld and repaired because snapshots cannot prove continuous stability. If evidence is missing, the answer should say that briefly. Historical assistant messages are not treated as verified observations.

## Spoken conversation and targeted visual checks

Replies default to one or two short sentences, without timestamps, frame recaps, markdown or statements that the assistant is about to check something. The answering prompt states exactly whether it has a current image or only historical text. With an image, it must reassess the entire view, including background, edges, objects and requested printed text, rather than copy an earlier denial. If text is too small to read, it should distinguish that from an object being absent. It must preserve uncertainty and never assert a location merely because an object disappeared from view. These are instructions and validation checks, not proof of visual accuracy.

Try “Do you see anything in the room that says Google?” while the pillow is visible, then “What color is it?” and “Can you make that one sentence?” The final context status reports the actual image count and dimensions; a camera failure reports no current image. Live success requires a new post-restart hardware test. The screenshot incident itself showed zero images in the affected conversation requests, so those denials did not establish a perception failure.

## Model choice

| Preset | Model | Purpose |
|---|---|---|
| live (default) | mlx-community/Qwen2.5-VL-7B-Instruct-4bit | Live-tier baseline; ~5.64 GB public MLX files |
| deep | mlx-community/Qwen2.5-VL-32B-Instruct-4bit | Optional on-demand larger tier; ~19.8 GB public MLX files |
| quality | mlx-community/Qwen3.5-27B-4bit | Newer-family comparison; ~16.1 GB files; partially downloaded |
| balanced | mlx-community/Qwen3.5-9B-4bit | Smaller candidate for response time comparisons; downloads only when selected |

These are candidates, not a claim of the universally best model. Model revisions are fixed in `models.json`; the full dependency resolution is in `uv.lock`. Only one model resides in the worker at a time. MLX-VLM loads MLX weights and uses native MLX/Metal GPU kernels. Python handles scheduling and I/O; FastAPI transfers frames locally. JPEG encoding, preprocessing, vision encoding, and prompt processing still contribute to interaction latency.

## Architecture

```mermaid
flowchart TD
  camera[Desk Pro camera] --> buffer[Browser preview and short frame buffer]
  microphone[Desk Pro microphone] --> asr[Pause detection and local Whisper]
  typed[Typed message] --> priority[Conversation priority scheduler]
  asr --> priority
  buffer -->|Background monitoring samples| priority
  priority --> model[Single Qwen VLM through MLX-VLM]
  model --> mlx[MLX and Metal on Apple GPU]
  model -->|Direct answer| output[Streamed text and local macOS voice]
  model -->|Context request| tools{Python validates one tool}
  tools -->|Current view| fresh[Browser captures a permitted fresh image]
  buffer --> fresh
  tools -->|Past observations| search[CPU keyword and time search]
  history[(Local SQLite: 24-hour descriptions)] --> search
  fresh -->|Same VLM answers| model
  search -->|Same VLM answers| model
  model -->|Completed monitoring description| history
```

`app.py` owns API validation, model state, inference, speech and numeric metrics. `model_store.py` retrieves pinned public weights. `ui.js` owns preview, sampling and the motion gate. There are no outbound media requests. Downloading weights uses the Hugging Face Hub; after a complete download, set `HF_HUB_OFFLINE=1` before launching for offline model loading.

## Compare approaches

First keep model, output token cap, camera framing and prompt fixed. Run baseline and motion mode on the same repeatable scene script: still scene, move an object, stop moving, change printed text. Record missed changes as well as speed. Repeat with other models only after the first model works.

- **Baseline:** submits every configured interval when the worker is available.
- **Motion:** compares a 160 × 90 grayscale frame to the last submitted frame; submits on sufficient change or a 15-second heartbeat. This reduces VLM calls in still scenes; it does not intrinsically speed each model call. Lighting and camera movement can trigger it. A small important change can be missed.
- The preview remains live; interpretation is sampled still-image analysis, not continuous video understanding. The default submitted frame has a longest edge of 960 pixels; Experiment controls offers 640/960/1280/1920. Increasing this retains more camera detail at greater processing cost; model preprocessing can resize again.
- Displayed first-text and inference times are server measurements. Round-trip time additionally includes capture, JPEG encoding, local transfer and up to 500 ms of UI polling. MLX memory excludes other processes and is not total Mac RAM. Cold model load and warm-up must be reported separately.
- `logs/metrics.jsonl` holds numeric timings, model ID, sampling mode and timestamp. Skipped-frame counts remain in the current browser session. No speed claims have been established yet.

For a camera-free GPU smoke test from normal Terminal:

```bash
.venv/bin/python benchmark.py --model live --repeats 5
```

It uses an in-memory synthetic image, discards one warm-up, prints the interpretation and saves a numeric report under `logs/`. Check shape colors and text manually; timing does not establish quality. You can run the smaller model later with `--model balanced`.

## Guardrails and privacy

- Loopback bind, Host and Origin checks, same-origin assets, bounded JPEG dimensions, stale-frame rejection, a fixed model allowlist and no queued inference requests.
- No remote Python model code is fetched or trusted. No shell tools, autonomous actions, external browsing, medication decisions or alerts are available to the model.
- A separate system message treats image text as untrusted content, requests uncertainty and harmful-request refusal, forbids medication dosing, and asks for medical/legal disclaimers. These prompt instructions have not been validated against adversarial inputs. A disclaimer does not make unsafe advice acceptable. Strong policy enforcement and evaluation are future milestones.
- Raw frames, audio and conversation are kept in process/browser memory. Successful background visual descriptions are saved locally in `data/visual-history.sqlite3` for a rolling 24 hours; no raw images or audio are written there. Expiry runs every minute while the server runs and on next startup/access. Delete saved visual history in Settings. This is not a guarantee against operating-system swap, crash reporting or browser extensions. Close the tab and server when finished.
- Speech uses the selected installed macOS voice. Voice enumeration succeeded in ChatGPT; actual speech synthesis from its sandbox failed, so audible playback must be verified in the normal Terminal run.

## Incremental development

| Step | Scope | Exit check |
|---|---|---|
| 1A | Camera and local UI | Desk Pro preview at known resolution — verified at 1280 × 720 |
| 1B | VLM GPU inference and local speech | Normal Terminal launch; correct synthetic/object responses; audible English/Hindi; record latency |
| 1C | Model and motion comparisons | Same scene script, quality notes, call counts and measured timing |
| 2 | Local microphone and speech recognition | Push-to-talk implemented; capture/stop verified; local ASR + VLM + speech needs normal Terminal check |
| 3 | Strong guardrails and bounded conversation state | Prompt-injection tests, unsupported-request handling, policy evaluation |
| 4 | Local schedules, read/explain and safety check-ins | Deterministic timers outside the model; separately tested behavior |
| 5 | Reachy adapter and optional cloud features | Swap device adapters; explicit consent for any cloud processing |

Object detection/YOLO is deliberately deferred until the baseline is measured. Medication reminders and safety escalation must use deterministic services rather than trusting an agent loop or an image description.

## Development tests

```bash
.tools/uv sync --frozen --extra inference --extra test
.venv/bin/python -m pytest -q
```

The 16-test API suite uses synthetic JPEGs and WAV audio and requires no camera or GPU. It tests invalid inputs, cross-origin rejection, bounded concurrency, model/voice allowlists, cancellation and error reporting. It does not test vision quality, ASR accuracy or GPU execution. See [COMPARISON.md](COMPARISON.md) for controlled model comparisons.

See [MODEL_SELECTION.md](MODEL_SELECTION.md) for the model-selection review and remaining temporal-video work.

Sources: [MLX-VLM](https://github.com/Blaizzy/mlx-vlm), [Qwen3.5 27B MLX model](https://huggingface.co/mlx-community/Qwen3.5-27B-4bit), [Qwen3.5 9B MLX model](https://huggingface.co/mlx-community/Qwen3.5-9B-4bit).

See [LATENCY.md](LATENCY.md) for measured baseline delays, latency changes and a repeatable hardware check.

Automatic voice routing: Output voice defaults to Automatic; ASR language metadata and the Response language setting select the response locale. Hindi chooses an installed Hindi voice, preferring Lekha. Spanish prefers Mónica and English Samantha. Explicit response-language selection takes priority; a manually chosen voice affects playback only and never pins the VLM response language. Devanagari/Gurmukhi checks protect automatic output from an English fallback. Unsupported installed voice languages produce a visible message, not arbitrary English pronunciation.

Interruption: about 200 ms of sustained microphone activity cancels current generation/recognition and native speech, discards queued reply sentences and retains bounded pre-roll for the new question. Browser echo cancellation is requested, but native macOS say playback is not guaranteed to have complete acoustic cancellation on every setup. Adjust the interruption threshold in settings if speaker leakage causes false interrupts. Test with Desk Pro speakers and your normal speaking distance.

Language-switch correction: input detection is scoped to the current utterance; missing metadata never inherits a previous Hindi turn. Response locale is snapshotted with each queued question and displayed in the conversation. The model receives an explicit current-turn language instruction; English/Hindi replies get a narrow initial-script check with at most one retry using current images/question/observations and without old-language dialogue history. A failed retry stops that reply with an error rather than speaking a mismatched answer. This is not full language identification or a guarantee about mixed-language output.
