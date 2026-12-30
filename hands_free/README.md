# Hands-free startup on a dedicated Mac login

Open [Ten checks with Reachy Mini](guide.html) in a browser for the printable interactive checklist, sample letter and setup instructions. The installed service also serves the guide at [the local checklist](http://127.0.0.1:8767/hands-free/guide.html).

## One-time setup

1. Keep a keyboard, mouse and screen for initial setup. Create a **Standard** local user in [Users & Groups](https://support.apple.com/guide/mac-help/add-a-user-or-group-mchl3e281fc9/mac). The suggested short name is `ziggy`. Sign into that account once to finish macOS setup, then log out of it.
2. Back in the development login, double-click [Install-Ziggy.command](../Install-Ziggy.command). It prompts for the short account name, two separate data choices and a final confirmation. The Mac authenticates the administrator in Terminal. The installer uses that authorization only to run the receiving process as the selected standard user.
3. Decide whether to copy the existing profile, reminders and Reachy preferences. The separate cloud option transfers the optional Gemini credential and current usage state. This can enable paid lookups and exposes that credential to the automatic account. Leave the cloud option off to keep the new installation local only. For a public question a permitted cloud lookup can send the question and city. The runtime does not upload the camera stream or microphone. The cloud setting is independent of Reachy's own vendor services.
4. End any active manual monitoring. Log out of the development account completely. Sign in as the standard user. Allow background items and Local Network access for the installed processes if macOS prompts. Confirm that the wired IPs remain 10.77.0.1 on the Mac and 10.77.0.2 on Reachy. Keep the robot on its own [power supply](https://huggingface.co/docs/reachy_mini/en/troubleshooting). Chrome must be installed for all users in Applications.
5. Verify the [control panel](http://127.0.0.1:8767/record-room), voice, reminders and language choices with the screen attached. Make sure the desired voices are installed under this login. Close the control page and repeat the spoken test from the locked screen. A locked session stays signed in. Logging out ends it.
6. Set [Energy → Start up when power is connected → Always](https://support.apple.com/en-us/125517). Prevent automatic system sleep while connected to power. The display can sleep.

## Decide separately about automatic login

Keeping FileVault on requires a startup unlock after a cold boot. This is the recommended default on a Mac that holds personal data. You can use the dedicated account after a manual sign-in. Enabling the companion does not change this requirement.

For a completely unattended cold start, macOS requires [turning off FileVault](https://support.apple.com/guide/mac-help/turn-off-filevault-on-mac-mchlp2560/mac) and [selecting the standard account for automatic login](https://support.apple.com/en-us/102316). Turning FileVault off reduces startup protection across **the entire Mac**. Anyone who restarts it can enter the automatic account and may access its settings and credentials. Never select the administrator. The installer makes none of these changes. If an organization restricts these options, keep the manual unlock.

After deciding, shut down normally, wait for shutdown to finish, unplug, wait 30 seconds, and reconnect power. First test with a display and then without it. The physical power button on Reachy must already be on. If Reachy is still starting, the app retries. Test the full sequence before depending on unattended startup.

## Design review

- The original launcher loads both roles but a browser page owns the video, microphone, safety polling and reminder delivery. Closing its tab releases the head. The dedicated service runs exactly one private headless Chrome session through the same app code. Its panel does not acquire a second stream. The developer launcher and port 8766 remain independent.
- The service binds only to loopback on port 8767, before loading models. A conflicting process keeps its port. This is a local interface, not a remote management service. Avoid sharing the logged-in account with untrusted users.
- The installer stages the pinned Gemma 4 12B and Whisper snapshots, independent Python runtime, dependencies, Playwright driver and application in an account-private directory. The account needs about 9 GB of free space for the installed copy. The private build is under the administrator's Library/Application Support/Ziggy Installer. No personal data, model hub credentials, room recordings, visual history or incident history go into that kit. Optional settings are streamed at install time. The copies are independent after installation.
- The worker waits for the model and saved preferences, then calls the existing start-monitoring path. This wakes and centers the head, starts the Ethernet camera, enables safety reviews and starts ordinary conversation when enabled in preferences. A name is optional, even after a pause. Anyone nearby who asks a clear question may get a response. Saying “Stop listening” turns off the microphone for this session while video continues. Pause and resume the panel to start a fresh session. Reminders use the same care schedule. Saved object notes stay in the original account.
- The dashboard checks fresh video, a running microphone pipeline and incoming audio packets, head ownership and a recent safety assessment. It cannot verify speaker audibility, intelligibility or the accuracy of an assessment. The 12-clip fixed/following study predates this change. See [paired results](../experiments/reachy-bringup/PAIRED-FALLS.md).
- macOS restarts the process if it exits. The supervisor retries browser and connection failures with a delay of 3 to 60 seconds. An intentional pause persists across logins. Monitoring has gaps during startup and reconnection. A full process crash may lose an in-progress incident. An offline reminder may be missed. A simulated alert never places a call.
- Starting a different app with the same robot or keeping another user's concurrent session active can prevent automatic startup. If the panel is unavailable, check port 8767, background items, power and the dedicated account. If the panel reports connection errors, check Ethernet, robot power, [Local Network access](https://support.apple.com/en-is/guide/mac-help/mchla4f49138/mac) and other apps controlling Reachy.

## Reversible installation

The installer is intentionally first-install only. An existing target folder or LaunchAgent is preserved. In the standard login pause the companion, then move `~/Library/LaunchAgents/local.ziggy.hands-free.plist` out of LaunchAgents and log out. Move `~/Library/Application Support/Ziggy` aside if replacing it. Keep its `vlm/data` private. The separate development checkout is unchanged by uninstalling. Restore the previous login, FileVault and Energy choices separately.

## Reproduce the software checks

Run these commands in the private checkout. The kit is built from the local Python environments and cached snapshots. The test starts a temporary macOS job with a generated camera view, silent audio, isolated data and loopback networking. It does not register the resident's login item.

```sh
vlm/.venv/bin/python -IB hands_free/install.py prepare
"$HOME/Library/Application Support/Ziggy Installer/bundle/vlm/.venv/bin/python" -B -m unittest discover -s hands_free/tests -p test_startup.py
vlm/.venv/bin/python -IB hands_free/tests/run_rehearsal.py
```

The rehearsal forces an early exit to exercise macOS restart, then simulates a late robot, interrupted audio packets, a lost video track and a closed browser. It tests schedule entry, a saved checklist selection, pause and resume. Live tests of the microphone, head, speaker, physical power return and actual falls remain separate.
