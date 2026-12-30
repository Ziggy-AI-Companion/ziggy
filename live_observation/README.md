# User-controlled live test clips

Bookmark [the manual test app](http://127.0.0.1:8766/record-room) on this Mac. Both `Record-Real-Room.command` and `Start-Live-Session.command` use this address. After a restart, run either launcher before opening the bookmark. If the app is already running, use its existing tab.

1. Wait for Gemma 4 12B to load for both roles, then start video monitoring. Enable audio conversation to answer aloud.
2. Press **Start test** immediately before a safe, controlled movement.
3. Press **End test** after the movement. This saves the clip and leaves the original camera track, video monitoring, model queue and audio conversation running.
4. If the app checks in, answer naturally. No response or safety alert is injected by the recorder.

Video is recorded only between the two buttons, with a three-minute/100 MB limit. Stopping video monitoring also ends the clip. Another clip can be started after saving without restarting the app. Each clip gets a distinct folder and catalogue entry.

Timing and incident metadata continue for up to 120 seconds after End test, so a late check-in and its spoken reply can be associated with the clip. The recorder does not reset the model queue or clear an incident. Camera footage is not recorded during this metadata-only period. No raw microphone audio is saved; reply transcripts may be present in the local incident/timing logs.

## Local files

`recordings/<take>/` contains `camera.webm` (or MP4), `metadata.json`, `camera-timestamps.jsonl`, `timings.jsonl`, and `incidents.json`. `recordings/catalog.jsonl` indexes completed clips as **unreviewed controlled simulations**, in the development split. Review the footage before treating any movement as a labeled fall. Incomplete takes are not added as successful videos.

Video, transcripts, and evidence remain local and are excluded from Git. Restarting the recorder preserves saved files; the playback links of a previous server session are not restored automatically, so open the saved video file directly.

## Timing interpretation

- Camera callback records include wall-clock observation time, media time and browser presentation/capture metadata when available. These are not guaranteed sensor-exposure timestamps.
- Each safety-review request records the actual `captured_at` values for the submitted samples and its server receipt time.
- Observer and physical-reasoner calls record start/end times, model identity and job ID, without saving model inputs or image payloads.
- Speech requests and software playback states are recorded; state changes are sampled every 250 ms. A successful speech process does not prove sound was audible.
- Transcription requests, returned transcripts, spoken incident responses and resolved states expose the response path. Incident IDs and job IDs distinguish overlapping activity.

The metadata observer does not change model arguments, decision policy, scheduling or incident actions. Recording adds browser encoding and local logging overhead, so compare capture-on and capture-off runs when measuring performance.

Run storage tests with the existing Python environment:

```sh
cd live_observation
../vlm/.venv/bin/python -B -m unittest test_take_store
```
