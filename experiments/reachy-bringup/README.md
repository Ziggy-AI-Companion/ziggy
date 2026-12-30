# Reachy Mini Wireless bring-up — December 13, 2026

Development checkout: `ziggy`, independent of frozen version 1. Results and
private camera screenshots live in the ignored `results/` directory.

The microphone recovered after the cable at port K was reseated. Current camera,
speech, movement and fall-check results are in the [companion validation report](COMPANION-TESTS.md).
The entries below document the original hardware diagnosis.

## Initial bring-up

| Check | Result | Scope |
| --- | --- | --- |
| Wired control | Working at 10.77.0.2; route uses Mac en0 and robot eth1 | Persistent direct Ethernet; Mac 10.77.0.1/24, no gateway |
| Camera in Ziggy | 1280 × 720, approximately 30 fps; zero decoded frames dropped in a 17-second wired sample | Browser selected remote host candidate 10.77.0.2; about 2 ms WebRTC RTT in that sample, not camera-to-display latency |
| Speaker | User confirmed hearing the test; initial 30% volume was too quiet | Raised to 60%; subsequent comfort still to be confirmed |
| Microphone | Blocked: all-zero samples at hardware, shared ALSA capture, and browser | Capture switches enabled, gain at 100%; not a Whisper/model problem |
| Head movement | Commands accepted; measured yaw changed, but did not accurately follow the requested 8° turn and return | About 3° residual yaw; precise return-to-center remains unverified |
| Local conversation model | Correct short text response in 1.47 seconds | Gemma 12B for both roles; text input only, not microphone recognition |
| End-to-end spoken check-ins | Not yet verified | Waiting for microphone recovery; no claim of fall-detection validation on Reachy |

The first media session unexpectedly used Wi-Fi even though HTTP control used
Ethernet. The self-assigned link-local subnet was replaced with the dedicated
10.77.0.0/24 subnet and both sides' media candidates were restricted. A later
browser sample selected 10.77.0.2 and Ethernet transmit counters increased.
The earlier Wi-Fi sample must not be cited as a wired measurement.

Microphone direct capture returned 96,000 zero-valued stereo PCM samples over
three seconds. A vendor diagnostic's separate hardware recording also contained
only zeros (32,000 samples). The audio processor reported zero energy on all four
microphones. The robot's audio firmware reports 2.1.2; it was not flashed or reset.
Pollen documents a reversed/damaged microphone FPC cable as a possible cause of
all-zero capture. A physical power-cycle was requested before drawing a hardware
conclusion. Do not remove the shell or change cables while powered.

The vendor `reachyminios_check` script has side effects: it changes mixer levels,
temporarily releases media, and restarts the daemon. Its older system-level
plugin/camera checks reported failures despite the working live WebRTC camera;
those are not evidence that the live camera failed. Output volume was restored
to 60% afterward. Do not rerun it casually during a user session.

## Software checks

- Four focused transport tests passed: wired-candidate filtering, mDNS filtering,
  playback failure cleanup, and stopping playback on interruption.
- Existing Python app/safety checks: 61 passed, two failed. Both failures were
  reproduced in a fresh extraction of frozen `ac-v1.0.0`: stale expectations for
  default model selection and maximum evidence age. Detection policy was not
  changed to satisfy those old assertions.
- The existing browser flow suite stops at `RAG enable reflected from server`;
  the identical failure was reproduced with the frozen baseline sources.
- All 85 application dependencies remain compatible. The original version 1
  process on port 8766 remains running and its source was not edited.

Run the isolated hardware-free transport checks:

```sh
vlm/.venv/bin/python experiments/reachy-bringup/test_transport.py
```

## References

- [Pollen troubleshooting: microphone silence and restart](https://huggingface.co/docs/reachy_mini/en/troubleshooting)
- [Pollen media architecture](https://huggingface.co/docs/reachy_mini/en/SDK/media-architecture)
- [Audio controls and microphone processing](https://huggingface.co/docs/reachy_mini/en/platforms/reachy_mini/media_advanced_controls)
- [Pollen SDK 1.16.0 source](https://github.com/pollen-robotics/reachy_mini)

Network and device changes are local. No merge into main or AC-v1 is authorized.

## After the physical power-cycle

Robot uptime confirmed the restart (three minutes); Ethernet address 10.77.0.2
was retained and the camera resumed at 30 fps over the wired candidate. Speaker
volume remained 60%. A four-second direct microphone capture still returned
128,000 zero-valued stereo samples with capture enabled at 100%. The browser
showed only approximately one PCM quantization step at peak (0.0000305), with
RMS 0.00000232: this is not evidence of intelligible microphone input. The
diagnostic now distinguishes this negligible signal from a usable input.
The microphone remains blocked; spoken conversations and reassurance after a
fall cannot yet be validated. Next physical check: the microphone ribbon cable,
following Pollen's guide with the robot powered off.

## After reseating microphone cable K — silent verification

The user reseated the microphone ribbon at K and restarted Reachy. The previously
all-zero input recovered. An eight-second direct capture yielded 256,000 stereo
PCM samples: each channel had peak 64, RMS 18.73, and 126,058 nonzero samples.
A separate five-second browser test measured peak 0.002106 and RMS 0.000526 in
normalized float units. These quiet-room measurements verify signal delivery
from the robot into Ziggy; they do not establish intelligibility or ASR accuracy.

No speaker output, spoken prompts, or head movement were used. Reachy's speaker
was muted to 0%, playback stopped, and Ziggy conversation/monitoring left off
to honor the user's request for silence. Keep that mute until the user is ready
for audible testing. Spoken conversations and fall-response tests remain pending.
