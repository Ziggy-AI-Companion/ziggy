# Native Ziggy V2 verification

The reference release is `nativeziggy-v1` at `9480ceb`. The V2 trial runs in a separate worktree. The live V1 startup configuration, robot firmware and hardware settings were left in place.

## Reminder schedules and movement during alerts

The trial used a temporary profile, generated speech, a recorded fall and a simulated Reachy controller. No real reminders, robot settings or external contacts were changed.

| Check | Result |
| --- | --- |
| Speech through the local recognizer and Gemma | Requests for tomorrow, every weekday and in ten minutes each produced a proposed schedule. Each save waited for spoken confirmation and appeared in the dashboard data. |
| Calendar | One-time, daily, weekly, monthly, yearly and fixed-interval entries survived a profile reload. A second poll for the same minute produced no duplicates. The tests also covered midnight, the 31st, leap day and a clock change. |
| Simulated alert | With following enabled, an alert suppressed speech gestures while the onboard tracker stayed enabled. A spoken all-clear resolved the incident and gestures resumed. Standby and a disabled tracker remained off. A page capture still held the head still. |
| Replayed fall | The recorded fall prompted a check-in. After a spoken all-clear, conversation and reminder retrieval worked, with no second check-in during 20 seconds of rest. The same replay exercised letter reading and a room search. |

The combined software run passed 234 application checks and 265 separate safety and follow-up checks. The dashboard tests also passed. Home detection accuracy and physical tracking still need live testing.

## Natural requests for help

During the live V2 test, the English fall report and alert request raised a simulated alert. A later mixed-language request was poorly transcribed, and the chat reply contradicted the open alert. The V2 follow-up keeps the actual status available and lets the local conversation model interpret other requests for immediate help.

| Check | Outcome |
| --- | --- |
| Text examples with local Gemma | The first pass treated a quotation as a request. After the fix, all 20 requests triggered and all 32 other examples stayed clear. The same examples were used during development, so these counts cannot estimate performance at home. |
| Generated English speech | “Call for help” opened a simulated alert. A follow-up got the existing status without a duplicate. An indirect request about being stuck on the floor worked while awake and in voice standby. |
| Generated Hindi and mixed speech | All three test requests raised a local simulation through Whisper Auto. Two transcripts contained errors. No original room audio was replayed. |
| Real letter | The user confirmed spoken Hindi but reported incorrect or missing details. The sample library notice passing in software does not resolve accuracy on that real page. |

## Voice fixes after the first V2 home trial

These checks used generated speech and a fictional library letter. The local speech and vision models ran on the Mac. A simulated speaker, camera and movement controller replaced Reachy.

| Request | What the replay checked |
| --- | --- |
| “Can you initiate an emergency alert?” | One local simulated alert even without a visible person. Repeating a request during that incident did not open a second one. A check-in opening mid-request kept its original ID. Negated, quoted and unrelated help phrases were rejected. |
| “Can you read this letter in Hindi?” | Parakeet and Whisper Auto both handled the English request. Gemma produced a short Hindi summary with the correct return date. The Hindi follow-up used the same photo with a blank camera view. Whisper Hindi also handled a request and follow-up spoken in Hindi. |
| “That was great, Ziggy go to sleep.” | Standby paused conversation and tracking. A simulated help request still worked. Clearing the test alert left the system quiet until “Ziggy, wake up.” A question about the command did not put Ziggy to sleep. |

The continuous Whisper Auto replay also exercised all five uses. A spoken reply cleared the recorded fall check-in. There was no repeat during the following 20 seconds of rest. In two runs the latest frames reviewed were 16.49 and 16.38 seconds into those holds. Conversation and reminder retrieval continued. Repeating one clip cannot establish overall fall detection accuracy.

Live acoustics, camera focus and speaker audibility still need a home retest. Voice standby keeps the microphone available locally. Full sleep from the dashboard disconnects it.

## What ran

| Check | Result |
| --- | --- |
| Native Ziggy suite | 222 tests passed, including voice, camera, safety, standby, profile persistence, local dashboard controls, and recovery after Mac sleep. |
| Dashboard behavior | The JavaScript checks passed. Switching the recognizer changes the Apply button state. A voice change refreshes an untouched form. An unsaved dashboard edit prompts a reload decision. |
| On-device speech and vision | All five uses passed with Parakeet and Gemma. The final continuous Whisper Auto and Gemma trial also passed all five, including corrections, refusal and removal of a daily reminder. Audio was generated and the physical robot was simulated. |
| Reminder changes | The assistant proposed seven PM, waited for confirmation, accepted a correction from eight to nine PM, preserved the entry after a refusal, and removed it only after a separate confirmation. A restart check loaded the saved item and delivered it once in the simulated clock test. |
| Hindi | Whisper Hindi, Gemma and the local Hindi voice completed a greeting, a reminder question, standby, a simulated request for help during standby, and wake. The speech filter preserved Hindi vowel marks. |
| Startup package | The private package passed offline startup checks, including local model loading, GPU availability and the required camera and audio components. The Hindi recognizer also loaded using the existing V1 speech environment with the V2 package. |
| Older application suite | 508 passed and 26 failed on each version, with identical failure lists. V2 changes how its local observer handles copied timestamps. The V1 source and installation remain separate. |

## What the five-use-case replay checked

1. **Conversation.** The local assistant answered arithmetic, kept medical advice separate from saved reminders and routed a public question to the disabled lookup service. No Gemini request was sent.
2. **Reading.** A library notice was summarized, and follow-ups about the return deadline used the same photo. The simulated tracker stayed paused during playback.
3. **Reminders.** The assistant read the saved daily schedule. The test used a temporary profile.
4. **Safety.** Recorded RGB frames from URFD `fall-01-cam0` triggered a check-in. A spoken reply during the prompt resolved it. The last view was held for at least 20 seconds while two more questions were asked. The incident stayed resolved. Separate tests covered help with no person visible, including paused video, and duplicate help requests.
5. **Object finding.** The assistant identified the white pillow on the blue sofa to the left. The mock head returned to center and tracking resumed.

## Why the observer changed

An isolated copy of V1 and an early V2 run both reopened a check-in on an unchanged view. In the V2 trace, Gemma copied the input timestamps instead of giving a visual decision. The output stopped midway through the list. The earlier system could identify a complete copy, but a partial one left a gap in the review history.

V2 asks for a decision after the timestamps on follow-up reviews. If the model starts copying that list, Ziggy stops the copy and retries the **same images once**. An invalid second answer still reports a failed review. A separate test confirms a new fall after an all-clear opens another incident.

After an all-clear, a full batch of byte-for-byte identical pictures from one continuous viewpoint can be reviewed using fewer copies. The first and last image times and at least four samples are retained. Any changed frame, turn or interruption keeps the full batch. This addresses repeated identical frames. It does not establish a speedup on a live, changing camera feed.

| Recorded fall in the initial V2 comparison | First detected review from clip start | Check-ins during the following 20 seconds of rest | Latest frame reviewed by the end of the hold |
| --- | --- | --- | --- |
| Parakeet v3, isolated | 8.97 s | 0 additional | 11.31 s into the hold |
| Whisper Small Auto, isolated | 9.08 s | 0 additional | 10.83 s into the hold |
| Whisper Small Auto, after conversation, reading and room search | 15.06 s | 0 additional | 12.72 s into the hold |

All three trials used the same clip. Times start at **clip start**, before the fall. In the continuous session, Gemma flagged the fall at 15.06 seconds on imagery through 8.67 seconds. That review took 6.38 seconds from its last frame to the decision. At the end of the hold the last reviewed frame was still 7–9 seconds old. Timing varies with the workload. One repeated clip cannot establish overall detection accuracy or rank the recognizers.

## What remains to check

A synthetic short “मैं ठीक हूँ” was misheard in isolated recognition tests. The safety controller leaves unclear responses open. Verify Hindi with a person in the room, especially brief replies, mixed-language speech, and background voices. Use the dashboard simulation and keep the manual clear button available. No live fall is needed.

These tests used simulated robot connections. They do not establish fall recall, physical microphone performance or restart behavior on an installed V2 login. The Mac's media scanner reported an optional GStreamer Python plugin warning. The required WebRTC, camera and audio elements passed their checks.

The 26 inherited failures include older test expectations for separate Cosmos and Qwen defaults, previous safety and review behavior, and evidence handling. V1 currently defaults to shared Gemma roles. The comparison establishes the failure list for this candidate. It does not resolve those V1 issues.

## Repeat locally

Run these checks from the V2 folder with the installed offline environments. The speech tests use a private temporary profile and port 18766. Run them one at a time. Use a local copy of the URFD export for the optional final argument.

```sh
cd experiments/reachy-official
../../vlm/.venv/bin/python -Bs -m unittest discover
node test_dashboard.js
.venv/bin/python -Bs check_help_phrases.py
ZIGGY_RECOGNIZER=whisper ../../vlm/.venv/bin/python -Bsu check_session.py --natural-help --mixed-help
../../vlm/.venv/bin/python -Bsu check_session.py --only-v2 --edits
ZIGGY_RECOGNIZER=parakeet ../../vlm/.venv/bin/python -Bsu check_session.py --v2-commands
ZIGGY_RECOGNIZER=whisper ../../vlm/.venv/bin/python -Bsu check_session.py --v2-commands
../../vlm/.venv/bin/python -Bsu check_session.py --hindi
../../vlm/.venv/bin/python -Bsu check_session.py --only-fall --fall-clip /path/to/fall-01-cam0.mp4
../../vlm/.venv/bin/python -Bsu check_session.py --v2 --room --fall-clip /path/to/fall-01-cam0.mp4
ZIGGY_RECOGNIZER=whisper ../../vlm/.venv/bin/python -Bsu check_session.py --v2 --edits --room --fall-clip /path/to/fall-01-cam0.mp4
```

See [the home trial guide](NATIVEZIGGY-V2.md) for the controls and the differences between voice standby, full sleep and Mac sleep.
