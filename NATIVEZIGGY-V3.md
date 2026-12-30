# Native Ziggy V3

**Standard release** · [Native Ziggy V3.0.0](https://github.com/Ziggy-AI-Companion/ziggy/releases/tag/nativeziggy-v3.0.0). This guide describes the home installation used for testing.

## Automatic startup

After a restart, the configured Mac signs in to the dedicated `ziggy` account. Its login job starts one V3 session and opens the [V3 dashboard](http://127.0.0.1:8770/record-room) in Chrome. Keep Reachy powered and connected by Ethernet. Close the phone conversation app. Wait for the spoken greeting, then check that the preview and last video review are advancing. No manual launcher is needed on that account.

The login copy starts with Gemma 4 12B for both roles and Whisper Small in automatic language mode. It reads the dedicated account's existing profile, reminders and optional public lookup settings. These stay on the Mac. A separate manual session uses its own local data.

To install this release on the configured Mac, sign out of Ziggy and run [Update Reachy Login](Update-Reachy-Login.command) from the prepared V3 worktree. The installer uses the local models and environments. It verifies a fresh package as the standard user before changing the login job. It preserves the prior package and saves the previous job beside it as `startup-before-<new package ID>.plist` in the Ziggy account's `~/Library/Application Support/Native Ziggy` folder. Keep that file for rollback. The older Restore Ziggy Login command selects the original pre-Native app.

## Optional manual testing on the development account

1. Use one session at a time. Sign out of the dedicated Ziggy account, end any V2 session and release the robot in the phone app.
2. On the Mac, open [Start Reachy Local](Start-Reachy-Local.command) in the V3 folder. This starts the camera, microphone, speech, visual checks and reminders. Open the [V3 dashboard](http://127.0.0.1:8770/record-room) after startup. Check the **Native Ziggy V3** label.
3. For the first live trial, keep the area clear. Check normal conversation and side-to-side tracking at eye level. Use a sample page to check that the head stays still while reading and that following resumes. Avoid floor tests, forced movements and contact. Stop following if the gap narrows, motion looks wrong or the motors sound strained.
4. To end the trial, use [Stop Reachy Local](Stop-Reachy-Local.command) and wait for the launcher to exit. Closing the browser leaves Ziggy running. To go back, use the original V2 folder's `Start-Reachy-Local.command`. Both versions use the same local speech port. V3 has a private copy of the settings, model selection and reminders. Subsequent changes stay in their respective copies.

## How voice standby works

Say “Ziggy, go to sleep.” Ziggy pauses the live preview, camera reviews, visual fall checks and conversation. It asks Reachy to run its own rest movement. The microphone stays on for local recognition of wake and help requests. Scheduled reminders stay available. A spoken request for help raises a simulated alert. No outside call is made.

Say “Ziggy, wake up” or click **Resume conversation**. Wake can be requested during lowering. Ziggy lets Reachy finish the movement before requesting a single wake. After the robot confirms it is upright, Ziggy restores video if it was previously on. The Follow speaker setting is preserved. If motion cannot be confirmed, check the dashboard before relying on the camera.

Audio and video share the same wired connection. Voice standby suspends Ziggy's use of video. For a complete media disconnect, use **Put Reachy to sleep** on the dashboard. Use **Wake Reachy** there to reconnect. Voice commands are unavailable while disconnected.

## Who controls the head

**Reachy owns physical interaction.** Its [native tracker](https://github.com/pollen-robotics/reachy_mini/blob/main/docs/source/examples/head_tracking.md) chooses where to look and runs at full strength. Ziggy does not set a sideways angle limit for following, steer from the Mac frame by frame, or wait for a higher face. Keep these rules when making future changes. Letter capture still holds the head and antennas. An explicit room search uses Reachy's standard left and right poses.

The [Mac safeguard](experiments/reachy-official/front_clearance.py) watches existing pitch reports. A steep tilt or a fast descent toward it can trigger one correction. The [mode controller](experiments/reachy-official/onboard.py) sends a shallower pose with the measured heading, roll and translation. It briefly resets the native tracker to clear the old downward aim and immediately requests full following again if it is still on. The reset can briefly interrupt tracking. Only another correction waits for the head to level. Following does not wait. A camera hold, muting, loss of telemetry, a motion fault or another app taking over can still pause movement.

**This is a best-effort response.** The robot can move faster than the Mac can react. Contact remains possible. Leave testing at eye level. No changes are installed on the robot.

## What we checked

[Head height and face angle](https://huggingface.co/docs/reachy_mini/API/utils) are separate controls. Measurements below come from this robot in a supervised, slow trial.

| Start | Measured result | Observation |
| --- | --- | --- |
| Usual height | 18.3° down with room. At 24.9° the gap was close. | Returned slowly with no reported contact. |
| Raised about 5.7 mm | 10.1° down | Clear and quiet. |
| Looking 6.8° up at usual height | 7.4°, then 13.7°, then 15.8° down | Clear and quiet. Returned to neutral. |

A 14° request measured 18.3° on one approach and 13.7° on another. Those readings motivated the use of measured position. The trials did not establish a maximum safe angle or reproduce the contact. A separate read-only check received 109 fresh pose packets in about 2.2 seconds.

In a later tracking trial the sensor reported 35.2° down. Replaying the same sequence through the new logic flagged that dip 65 ms earlier, 276 ms before the recorded peak. This measures the software decision only. The physical stopping angle is unknown.

- The controller check runs the installed Reachy 1.16 software with simulated motors, camera input and sound. It checks full tracking through 51 seconds of low or missing face input, targets on both sides, 505 room-search positions, steady page capture, and native sleep and wake.
- Offline conversation checks use local speech and vision models, synthetic speech, a sample letter, temporary reminders, a recorded URFD fall with an all-clear and a white-pillow search. A single replay cannot establish accuracy in a home.
- For a repeatable standby test, use `check_session.py --only-v2 --repeat-wake` from the integration test directory. The V2 flag selects the inherited voice scenarios. This V3 test includes one minute of standby, ignored ordinary speech, a simulated alert, a repeated wake command and a fresh preview.

### Supervised home check

Three voice sleep and wake cycles reached the physical rest position, paused visual checks, returned upright and resumed both following and fresh visual reviews. One wake needed the second local speech pass. During normal tracking after one downward correction, the measured heading ranged from about −35° to +17°. This test did not establish a safe maximum tilt. One earlier sleep request joined the greeting and name into a single word. The follow-up parser change covers that transcript in software and still needs a live check after relaunch.

**Rollback** on the original development machine uses the local tag `nativeziggy-v3-before-voice-sleep-42f9593`. That earlier trial can hold tracking at 1% after a dip. The separate V2 installation is unchanged.
