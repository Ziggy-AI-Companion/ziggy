# Ziggy — Reachy Mini development

Created December 13, 2026 from the validated `ac-v1.0.0` tag, commit
`83a35150b27e4f6d7a4953fdcfa04e656225fc86`.

- Branch: `ziggy`.
- Independent Python 3.12.15 runtime: `vlm/.runtime/python`.
- Independent environment: `vlm/.venv` (same installed package versions as version 1).
- Independent model files: `vlm/models`, `vlm/safety_benchmark/models`, and
  `experiments/november13-overnight/results/hf` (the pinned Gemma cache).
- Independent private settings and history: `vlm/data`.
- Start with `./Start-Ziggy.command`; use `http://127.0.0.1:8767/record-room`.
- The original launcher under `live_observation/` remains unchanged and uses 8766;
  use the new root launcher for Ziggy to avoid connecting to the version 1 app.

The model and package files are APFS copy-on-write copies, not links or hard links
to version 1. Later modifications consume their own disk space. Two running apps
still share the physical GPU.

The original installation, rollback copies, credentials, profiles, recordings,
runtime, model weights and generated evidence remain on the development Mac.
This historical setup is separate from the [V3 installation](NATIVEZIGGY-V3.md).

## Optional dedicated login

For unattended startup, see [hands-free installation and security choices](hands_free/README.md)
and [ten checks with Reachy](hands_free/guide.html). Start with the dedicated standard login
and verify it before deciding about FileVault. The existing manual launcher still uses
its own interactive browser tab. The installed version runs its own background tab,
with a separate control panel at the same local address. Run only one at a time.

## Reachy integration

The root launcher now selects Reachy at `10.77.0.2`. Mac Ethernet (`en0`) is
`10.77.0.1/24`, without a gateway. Reachy's USB Ethernet adapter (`eth1`) uses a
persistent NetworkManager connection named `ziggy-direct`, with no default
route. Wi-Fi and its Internet route remain unchanged. Set `ZIGGY_REACHY_HOST`
and `ZIGGY_ETHERNET_IP` if intentionally using a different direct subnet.

The browser receives H.264 video and Opus microphone audio directly over local
WebRTC. The app proxies signaling to the wired robot only, filters both sides'
ICE candidates to the wired addresses, and does not use cloud signaling or
relay servers. Robot firmware may have independent vendor services configured;
this integration does not change those account settings.

The default observer and conversation roles share the local 4-bit Gemma 4 12B.
For the Cosmos demonstration, launch a stopped Ziggy with
`./Start-Ziggy.command --cosmos`. This loads Cosmos-Reason1-7B-4bit for
observation and Gemma 4 12B for conversation at the same URL. A regular
launch selects the original Gemma pair.

With Reachy powered and connected, **Start video monitoring** also wakes the
robot. The browser waits for the motor service, a measured upright head and
live frames. **Stop video monitoring** lowers the head and releases the
motors. Another robot app holding motor control must release it first.

When Reachy is ready, it says **“Hello! I'm here to help whenever you need me.”**
This requires both local model roles, a warmed speech recognizer, a raised
head, current frames, a successful safety review for this session and new
microphone packets. Keep audio conversation, safety monitoring, spoken
replies and the Reachy speaker enabled. The greeting waits during check-ins,
reminders and conversation. It uses the same voice and echo filtering as
ordinary replies. Nearby speech cannot cut this one greeting short. A safety
check-in can interrupt it, and you can answer while Reachy asks its question.
There is no wake word to say first.

Starting monitoring manually or resuming after a deliberate pause gives
one new greeting. In hands-free mode, reconnecting the background browser
does not repeat a greeting that already played. Reachy reports playback
start. Only a person in the room can confirm audibility.

The camera continues capturing during conversation. While audio is enabled,
each question is accepted directly, even after a long pause. A greeting is
optional. Direct check-ins ask “Are you okay?” and soft check-ins ask
“Are you comfortable?” While Reachy speaks, the browser sends short samples
to the local Mac to listen for interruptions. Ziggy compares them with its own
recent synthesized audio in memory. It estimates delay and reflections, reduces
predictable echo before transcription and checks the remaining sound and words
for repeated output. The full turn stays available for transcription.
An interruption can stop a conversation or a pending question. It never
answers the question, stops a final alert or cancels a reminder.
A change in sound direction can help
reject ambiguous interruptions. Ziggy does not identify speakers. Someone
else or a TV asking a clear question may still get a reply. The same
optional public lookup settings apply to accepted requests.

With Reachy selected, Ziggy synthesizes speech locally, plays a temporary WAV
on the robot and deletes it from both devices. The delivery clock on this output
uses the WAV duration plus a short allowance. Selecting the Mac Studio speaker
routes speech to that specific output and keeps Reachy's microphones as input.

Use **Preview Reachy camera** and **Test Reachy microphone** at
`http://127.0.0.1:8767/record-room`. Preview alone does not start safety monitoring.
The microphone test measures five seconds in memory and saves no audio.
Disconnected or stalled camera streams stop monitoring instead of repeatedly
analyzing a frozen frame. Reconnect using the preview/monitoring controls.

Start video monitoring raises Reachy's head. Ziggy approaches center from the same
direction and uses the head's measured yaw and pitch to correct its position.
The monitoring controls show when the head is ready. Stop video monitoring
lowers the head and confirms its supported resting pose before releasing the
motors. Closing or refreshing the monitoring tab also releases it. A camera-only
preview does not wake the head.

The tab where you start video monitoring owns that session. You can open the
bookmark in another tab to see or answer a check-in. Reachy speaks each
check-in once across the open tabs. On the tested desktop Chrome, you can
switch to another tab and keep monitoring while the Mac is awake. Ziggy uses
incoming camera frames to tell when the video was last received.

The app's 85-package Python environment was not changed. SDK/browser diagnostics
have a separate ignored environment at `experiments/reachy-bringup/.venv`.
The application uses native browser WebRTC and does not need that SDK environment
to run. See `experiments/reachy-bringup/README.md` for bring-up findings.


## Try the companion

**Start video monitoring** raises the head and, by default, also starts audio.
You can disable **Start audio conversation with video monitoring** under
**Companion settings** and start audio separately. Your companion's name is
optional when speaking. No timeout locks the microphone behind a greeting.
**Ask one question** opens the microphone for a single turn when it was off.
**Stop audio conversation** or “Stop listening” closes the microphone.
Video continues if enabled. With the mic off, use the on-screen buttons to
answer a check-in. Start audio again to answer by voice. Alerts stay local.

If a gesture leaves the head slightly off target, Ziggy verifies motor support,
recenters the camera and pauses optional gestures for that session. An actual
loss of support or a failed recovery still stops monitoring with a visible error.

**Speaker volume** has separate controls for Reachy and the built-in Mac Studio
speaker. Each slider changes that device’s actual level, including mute at 0%.
Changing the Mac level also affects other sounds using its built-in speaker.
Choose which device delivers replies under **Companion settings → Spoken replies**.

| What to try | What Ziggy does |
| --- | --- |
| “Find my glasses.” | Checks the front, sides and tabletop as needed. Returns to center after each look. If it has an earlier sighting, it gives the time. |
| “How much water is left in my glass?” | Uses a fresh view to locate the glass and inspect the water line up close. Gives an approximate fill height. If the line is hard to see, Ziggy can try another view or ask you to bring the glass closer. |
| “Read this letter.” | Checks the framing, reads visible text with on-device OCR, or asks for the whole page or a closer view. |
| “Remember the left view as my side table.” | Saves a short local description and the viewing direction. “What changed near my side table?” revisits that direction. |
| “Check the floor.” | Looks down and returns to center. For a possible fall, the optional automatic look follows the first delivered check-in. It uses the visible person’s recent bearing when the robot captured the triggering frames. With ambiguous people, stale observations or an independently positioned fixed camera, it looks down in front. |
| Walk across Reachy’s field of view. | **Follow a person walking during monitoring** uses face and torso positions locally, including in silence. **Follow the speaker during conversation** adds speaker direction and aims a little higher for eye contact. These switches work independently. |
| Listen to a spoken reply. | With **Gentle head and antenna gestures** on, the antennas take turns moving during speech. The camera keeps its bearing. Safety check-ins take priority. |
| Unplug the optional fixed safety camera. | With **Use Reachy if the selected fixed safety camera disconnects** on, Ziggy checks for fresh wired robot frames and switches the safety feed. An existing incident and its response deadline keep running. |

During speaker following, Ziggy limits turns to 18° on either side when Reachy
is the safety camera, or 27° with a separate fixed safety camera. Vertical
tracking aims for at most 8° or 12° respectively. Reachy returns to the front
periodically to preserve the room view and when a check-in opens. Starting
video monitoring raises the head before the conversation starts. In an audio-only conversation the microphone can
hear the question while the head is still rising from rest.

The **Room task** controls also work without voice input. Object sightings and
named views stay on the Mac as text. **Forget saved objects and places** removes
them. **Confirm current room view** sets a fresh tilt reference when the robot is
upright. A sustained tilt or a visibly shifted return from a scan displays a
position warning. Moving the entire setup horizontally can escape the tilt check.

A letter-reading request from a resting robot wakes and centers the head, then opens the camera. After the task, Ziggy releases the camera and rests the head if the task acquired them.

See [the feature validation results](experiments/reachy-bringup/COMPANION-TESTS.md).

To undo just the wired network setup, first stop Ziggy media, then restore Mac
Ethernet to DHCP with `networksetup -setdhcp Ethernet`, and remove only the robot's
`ziggy-direct` connection with `sudo nmcli connection delete ziggy-direct` over
its Wi-Fi SSH connection. Existing wired profiles and Wi-Fi were not deleted.

Develop changes only here, on `ziggy`. No merge into version 1 or main is authorized.
