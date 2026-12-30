# Native Ziggy V3

See the [standard V3 release guide](NATIVEZIGGY-V3.md) for automatic startup, testing and rollback. The [V3 dashboard](http://127.0.0.1:8770/record-room) opens after login on the configured Ziggy account.

The [home test guide](experiments/reachy-official/README.md) covers the wired connection, voice, stationary reading, safety checks, reminders and room searches. For the earlier release, see the [V2 guide](NATIVEZIGGY-V2.md).

The notes below describe the earlier browser application on port 8768. Keep it closed while running V3.

## Earlier browser trial

This Mac-only experiment starts from local `ziggy` at `15bdab2`. It has a separate folder, Python environment, model store and local profile. The original app, automatic login, launch services and Raspberry Pi controller are unchanged. No second Reachy app is required. Only one client should control the robot during a trial. The iPhone app can still compete for the device.

## Try it from your seat

1. Leave the wired Reachy connected. Close other Reachy applications and stop monitoring in the regular Ziggy session. If that app is still serving on port 8767, close the running instance before launching the trial. The launcher checks for both ports and never stops another app.
2. If the trial is already running, go directly to [the trial page](http://127.0.0.1:8768/record-room). Otherwise open [Start-NativeZiggy.command](Start-NativeZiggy.command) on the Mac first. Wait for both roles to show Gemma 4 12B and the status to read **ready**.
3. Select **Start video monitoring**. With the copied settings this also turns on the conversation. The greeting should play through the end. No wake phrase is required.
4. Ask “What is two plus three?” and then “¿Cuánto es dos más tres?” Listen for the language to change. During a longer reply, ask a different question. Listen for the reply to get quieter and stop. Afterward, check that normal volume returns.
5. Open **Test safety workflow** and press **Simulate possible fall**. Stay seated. Say “I’m okay” while the prompt is still playing. Check that it closes. Repeat with “Estoy bien.” For the next two simulations use “I need help” and “Necesito ayuda.” Each should show a local test alert. Acknowledge each alert, then ask another ordinary question. This prototype makes no emergency call.
6. Check a quiet interval, television or background speech, and a longer speech pause. Notice any spurious responses or cut-off sentences. Hold up a non-sensitive letter and ask “¿Puedes leer esta carta?” Check whether Ziggy gives the right details while video monitoring continues.
7. Stop video monitoring and audio in the page before closing it. Run [Stop-NativeZiggy.command](Stop-NativeZiggy.command) to release model memory. It checks the process, port and project directory. To return to the regular build, use the existing Ziggy launcher in its original folder and the [regular page](http://127.0.0.1:8767/record-room).

This trial uses a private local copy of the profile and companion settings. Edits and reminder deliveries in one setup do not synchronize to the other. This Mac has its own private copy of the approved Gemini settings. The key stays outside Git. **Optional cloud answers** controls whether public questions can go to Gemini. Weather and local event requests can include the saved city. API charges may apply. The camera, microphone and handwritten page images stay local. It preserves local visual history and optional recording controls. The speech timing service keeps only bounded audio buffers in memory.

## Conversation and safety

Reachy remains the microphone, speaker, camera and motion device. The Mac uses the local speech detection component from the [Reachy Mini Conversation App](https://github.com/pollen-robotics/reachy_mini_conversation_app/tree/2679150eefca398121e6d8685977dd139aee73b0) and a turn detector adapted from [Hugging Face speech-to-speech](https://github.com/huggingface/speech-to-speech/tree/b64b1f20639fe166929abad09bd8eaf644f1604d). [Source notes and license](vlm/native_voice/NOTICE) identify the adapted modules. Ziggy still owns the app session, conversation routing, vision, movement, reminders and safety decisions. The stock hosted conversation backend and Pi application manager are outside this trial.

- The browser sends the existing microphone stream to a loopback-only service in 32 ms blocks. Adaptive levels work immediately. Installing Silero manually enables the neural detector on the next audio session. The browser keeps listening during a reconnect.
- At the first plausible interruption, an echo check can temporarily lower Reachy’s ordinary speech to about 55% of the previous setting. A stronger independent check is needed to stop playback. A timer, end-of-playback handling and manual slider handling restore or preserve the intended volume. Abrupt disconnection can prevent restoration. Verify the volume after any power or network failure.
- The greeting is protected. Safety prompts remain interruptible and only the safety controller can resolve an incident. English and Spanish check-ins use stable system voices. A device failure or a missed utterance can still cause a false alert. Never rely on the prototype for emergency response.
- The two Gemma 4 12B roles share one set of 4-bit weights. Image review, reasoning and Whisper still take turns on the same Mac inference worker. The extra microphone detector uses CPU time. A long visual review can still delay a reply. The first trial targets English and Spanish. Hindi is a later validation stage.

## Choose a model without automatic downloads

Under **Model setup**, expand **Browse models & set up local voices**. Opening the page checks local files only. **Check Hugging Face** searches public MLX community image-and-text models. Use general model names as search terms. **Check size** inspects metadata and architecture support. Only **Download** fetches weights. A completed installation adds an option to the selectors. Stop monitoring and conversation before loading a different setup. Restarting the trial returns to the default Gemma pair.

New architectures can require an updated MLX runtime. The importer checks package size, disk space, configuration, pinned revision, weight checksums and container readability. It does not execute code from a model repository. Passing those checks cannot establish accuracy or a memory fit for a pair. The trial screens out packages above 40 GB on this 64 GB Mac.

Try one optional change at a time. Each requires a manual download.

| Option | What to test |
| --- | --- |
| Silero VAD | Try first if background sound causes interruptions. Restart audio and confirm that the page reports Silero. |
| Parakeet v3 | Select Parakeet and a fixed English or Spanish input language. Compare conversation transcription. Automatic language, open check-ins and profile replies keep Whisper. |
| Qwen3-TTS | Choose this conversation voice with Automatic voice and Reachy output. Compare first-reply timing and naturalness. System voices handle safety and provide a fallback. |

## Home follow-up

Refresh [the trial page](http://127.0.0.1:8768/record-room) after an update. Check **Optional cloud answers** before starting monitoring. Ask “What’s the weather today?” without naming a city, followed by “What kind of robot are you?” Ziggy should use the saved city for the lookup and describe Reachy Mini as a stationary robot that can move its head and antennas.

For a handwritten page, try “Read my handwritten notebook.” Hold one or two lines steady in good light for two views. Printed pages keep the fast local text reader. The additional handwriting reader asks the local vision model to read each view independently and checks for agreement before quoting its result. Two agreeing reads can still contain errors.

During ordinary rest, an explicit all-clear should keep the same resting position quiet. The app compares small in-memory views and can reconnect one brief camera turn to the same incident. A fresh descent, a different person, signs of distress or a request for help should prompt a new response. The comparison cannot identify a person or rule out a hidden change. Use the seated simulation above for voice testing. It does not exercise visual tracking. Do not stage a physical fall.

### Checks after the home feedback

| Check | Result |
| --- | --- |
| Optional Gemini lookup | A real weather question without a city used the saved location and returned a sourced answer. The reloaded browser showed the switch on and usable. |
| Continued rest | Three repeated final views from each of three recorded falls after an all-clear produced zero extra prompts. In a separate simulated camera turn, returning to the same view stayed quiet. A subsequent upright position and new fall triggered a check-in. Bed scenarios used controlled inputs. |
| Fall replay | In the same 12 URFD clips, 6 of 6 falls prompted check-ins and 0 of 6 ordinary activities did. Median time from clip start to decision was about 6.3 seconds. This excludes spoken playback. |
| Local handwriting | Using two offset views per [IAM handwritten line](https://huggingface.co/datasets/Teklia/IAM-line), 5 of 8 development examples and 6 of 8 fresh examples matched after ignoring case, spacing and punctuation. The other five were declined. These were scans, not camera images of the user's notebook. |
| Conversation and regressions | The bilingual seven-turn replay passed. 436 Python tests plus 3 subtests and all 31 JavaScript tests passed. The 29 Python failures matched the original checkout. |

These are limited software checks. Live interaction with the robot in the room still needs verification.

## Initial trial results

These software checks used generated audio, a simulated device connection and separate camera-recorded video replays. No room microphone, robot audio playback or physical movement was used.

| Test | Outcome |
| --- | --- |
| Whisper Small, 24 generated English and Spanish phrases across four voices | 22 exact normalized transcripts, 16 of 16 safety intents correct, 46 ms median warm transcription |
| Gemma 4 12B transcribing the same audio directly | 11 exact, 11 of 16 safety intents correct, 216 ms median warm transcription |
| Generated overlapping English replies and playback | 18 of 18 interruptions recognized, 6 of 6 echo-only cases ignored |
| Seven-turn browser session | English and Spanish arithmetic, two all-clears, two simulated alerts and a final ordinary question all passed |
| Rendered check-in audio | The English and Spanish audio files both transcribed back to the intended two questions |
| 12 URFD clips, camera 0, paired fall and ordinary activities 01–05 and 20 | 6 of 6 staged falls prompted a check-in, 0 of 6 ordinary activities prompted one. Median 6.2 seconds from clip start to decision |
| Automated tests | 73 focused Python checks and 3 subtests passed. All 31 JavaScript checks passed. Full Python suite had 403 passes and the same 29 failing cases as the original checkout, including earlier model and safety pipeline expectations and missing replay fixtures. |

The browser waited 0.52–0.55 seconds for a pause across seven turns. For the three ordinary questions it requested speech 1.27–1.82 seconds after the pause. This timing excludes synthesis, robot transfer and audible playback. Direct Gemma audio sometimes answered instead of transcribing. Whisper missed the short Spanish request “Lee esta carta” with two voices. The optional speech weights were absent, so the comparison cannot rank Parakeet or measure Silero and Qwen3-TTS. The trial still needs physical testing under simultaneous conversation and monitoring.

The [speech comparison](experiments/reachy-bringup/evaluate_native_speech.py) uses the installed recognizer and accepts `--gemma` or `--parakeet`. The [browser replay](experiments/reachy-bringup/evaluate_native_browser.py) requires an isolated test profile with a loopback robot and refuses the home setup. No test recordings or model files belong in Git.
