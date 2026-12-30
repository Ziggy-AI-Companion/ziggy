# Ziggy companion feature validation

## December 21, 2026 · Answering during playback

Use `vlm/.venv/bin/python -B experiments/reachy-bringup/evaluate_overlap.py`
for a silent test of the local transcriber and check-in routing. The fixture mixes
“Are you okay?” with three generated voices, two echo levels, delayed reflections
and noise. All 18 overlapping replies triggered an interruption before the
estimated end of the prompt. Six reassurances closed the simulated check-in.
Twelve replies asking for help or saying “I am not okay” reached the help path.
Six prompt-only controls remained open. The comparison without subtraction
keeps the same spectral checks and transcript router.

Run `node --test experiments/reachy-bringup/test_interrupt.cjs` for browser
handling and `vlm/tests/test_speech_interrupt.py` for the local endpoint,
stale replies, timers and simulated escalation. No physical hardware is
needed for these checks. A seated test after power-up is still needed for
the real microphone, speaker, room acoustics and a person's own voice.

## December 21, 2026 · Spoken replies after unattended startup

Run `vlm/.venv/bin/python -B experiments/reachy-bringup/evaluate_checkins.py`
with Node, the local Whisper snapshot and macOS voices available. This exercise
uses generated audio only. The 63 capture cases use the browser's segmentation
code, three voices, seven phrases and three signal levels. The 18 additional
cases use mixed audio directly at the recognizer, with an overlapping or
immediately following reply, or just the sound of the robot.

| Voice RMS | Clips captured on 6b2b372 | Clips captured after change | Expected route after change |
|---|---:|---:|---:|
| 0.040 | 21/21 | 21/21 | 21/21 |
| 0.011 | 16/21 | 21/21 | 21/21 |
| 0.006 | 0/21 | 21/21 | 21/21 |

The prior column counts only clips sent for transcription. The revised
recognizer and routing code also separated 12/12 generated prompt and reply
mixtures and ignored 6/6 prompt-only echoes. Levels are digital amplitudes,
not measured room distances. This test cannot reproduce the user's recording.

In a separate isolated Chrome run with real Gemma and Whisper, warming
Whisper took 3.64 seconds during startup. First transcription took 62 ms.
An active video review still added up to 1.62 seconds of waiting on the
check-in replies in this run. These measurements exclude physical speaker
output and the pause before a person finishes speaking.

For a live retest, confirm the dashboard reports fresh frames and incoming
audio. Ask a question without a wake word, then run a seated simulation.
Check that a clear reassurance resolves only its own incident, a request for
help produces the local simulated alert, and silence still escalates after
the second question. A finished clip waiting near the response deadline has
up to 2.5 seconds of extra processing time per prompt. Silence by itself
keeps the original timeout. No real emergency call is made.

## December 21, 2026 · Conversation without a wake word

Earlier results below describe builds that required a name. The current app
accepts questions immediately while the microphone is on. A large change in
direction can help reject ambiguous chatter. The system cannot identify who is
speaking or reliably distinguish every question on a TV from a resident.

Run `vlm/.venv/bin/python -B experiments/reachy-bringup/evaluate_listening.py`
from the Ziggy folder. It uses installed macOS voices, temporary synthesized
files, and the local Whisper model. It never activates the microphone or
speaker. All 30 generated examples reached the intended action on this Mac.
That measures routing. It does not measure word-for-word transcription accuracy.

| Generated input | Correct actions |
| --- | ---: |
| Direct questions or requests without a name | 12/12 |
| A greeting and a question | 6/6 |
| Overlapping thanks and media phrases | 4/4 |
| Replies during a check-in | 3/3 |
| Direct request for help outside a check-in | 1/1 |
| A real question interrupting playback | 1/1 |
| Delayed, attenuated speaker echo with added noise | 3/3 |

An isolated Chrome session with generated camera frames, local Whisper and
Gemma 12B answered “What is two plus three?” with five and “Hi Ziggy, what
is five plus seven?” with twelve. A generated “Thank you” during a simulated
Hindi reply did not create a user turn. With prompt delivery simulated, “I'm
okay” resolved a check-in and “I need help” raised a local test alert. The
simulated head controller recovered from a 5.2° pitch discrepancy during a
nod, kept its monitoring session and paused gestures. Separate tests confirmed
that an unsuccessful recovery still closes the session.

The room microphone, speaker echo, motor recovery and fall detection in an
occupied room still need a live retest with the [home checklist](../../hands_free/guide.html).
The full Python suite has the same 32 failing cases as commit `0871298`,
including missing video fixtures and tests tied to older model or setup flows.

## December 21, 2026 · Walking follow and camera handoff

The [paired comparison](PAIRED-FALLS.md) reports fall detections, unwanted check-ins and response times for the same recordings with Reachy’s head fixed and following. The [public demo](https://github.com/alishasingh5541/ziggy-reachy-cosmos) uses Reachy Mini and NVIDIA Cosmos for the [four original interactions](https://medium.com/@alisha5/i-built-a-private-ai-companion-for-my-grandmother-now-it-has-a-body-b36e0cf8879e) — multilingual conversation, reading letters, safety check-ins and scheduled reminders.

The physical regression starts with the head resting and both speakers temporarily muted. It opens a standalone letter-reading request from the browser, exercises a fixed-camera disconnect during a check-in, and checks both antenna encoders during replies on the Reachy and Mac outputs. A controlled target supplies a repeatable off-center position. A separate benchmark exercises the real person detector on the staged RGB recordings. [Physical regression script](verify_walking_handoff.py)

In the final hardware run the letter request confirmed upright before opening the camera, read the June 15 deadline of a fictional IRS notice using local OCR and returned to rest. At handoff, the fixed feed ended during an open check-in. The same incident, attempt and response deadline survived, with a fresh robot frame 9 ms old at verification. During a floor look prompted by that unmapped fixed camera, measured yaw was 0.54° and downward pitch 14.65°. With evidence from the robot camera and a controlled 15° target, measured yaw was 15.04° and downward pitch 13.29°. The floor look followed delivery of the initial check-in.

Both speaker routes produced six alternating speech gestures during their respective replies. Peak absolute antenna angles were 0.59/0.60 radians on Reachy output and 0.60/0.61 radians on Mac output. Each returned to approximately 0.17 radians at rest in the upright pose. Stopping monitoring returned the head to rest and disabled its motors. The exercise recorded encoder readings and spoken-output state, with both device volumes muted and restored afterwards.

All 327 existing browser checks and nine focused tracking and camera tests passed. The Python suite covering the application and robot returned 235 passes and three passing subtests. The 32 failure IDs matched the previous checkout. In the public build, all four companion scenarios passed. A live local model answered a Hindi arithmetic question and read the fictional IRS notice. No live household fall was staged for this comparison.

## December 21, 2026 · Browser wake, conversational movement and Cosmos

On Reachy Mini Wireless, two fresh browser sessions started from a resting head.
With the motor service initially running, the head and camera were ready in
16.64 seconds. With the service initially stopped, they were ready in 8.53 seconds.
The head finished within 0.75° of center on both axes in each test. Each stop
returned the head to its supported rest position and disabled the motors.
A prerecorded “Thank you” went through the normal speech input. The physical
antennas reached −0.84 and +0.81 radians during the reply. Both speakers were
muted for those checks.

A separate interactive weather query used the real saved city and returned a
Gemini forecast. Tests with an open visual context checked that only the
reconstructed public query was submitted.

The opt-in Cosmos observer and Gemma conversation pair opened check-ins on
6/6 staged falls and 6/6 daily activities from URFD, camera 0, clips 01–05
and 20 in each class. Median time from clip start to first check-in state
on the six falls was 5.62 s. The small replay is insufficient to estimate
home performance, and the ordinary-activity results show excess check-ins.

A further browser run confirmed live frames while safety monitoring was
armed. Closing a fresh tab partway through the next wake returned the
physical head to rest and left safety disarmed. The full Python regression
run passed 242 tests and three subtests. Its 32 failing test IDs matched the
previous checkout. All 327 browser logic checks passed.

## December 13, 2026 · Gemma baseline

December 13, 2026. Tested on the user's Mac Studio, with the local 4-bit Gemma 4
12B in both roles and a Reachy Mini Wireless on dedicated Ethernet. Test
settings, room descriptions, incidents and images from public datasets were
kept out of the user's working profile and out of Git.

## An ongoing conversation, moving speaker and water glass

The browser sent recorded speech through the normal microphone path, local
speech recognizer and Gemma. Both physical speakers were muted. A single
“Hi Ziggy” opened the conversation. After a 13.6-second pause, Ziggy
answered “What is two plus three?” and then “What is three plus four?”
without another greeting. It waited for its name again after two minutes
of actual silence. “Go to sleep” and the **End conversation** button also
closed the conversation. The one-question button still released a microphone
it had opened.

| What the test exercised | What the app and robot did |
| --- | --- |
| A moving speaker during a quiet pause | The real camera connection stayed active. The test supplied a public portrait in two positions to the local face detector and supplied no microphone bearing. Reachy’s position sensors confirmed 9.2° left and 7.9° up, then 7.0° right and 4.1° down. Two faces together gave no visual target. The head and antenna sensors also registered distinct greeting and reply gestures. |
| Asking how much water is left | The first camera view supplied to the observer contained no glass. Reachy physically tilted toward the tabletop, where the test supplied a glass with a marked fill height. The spoken answer was “The liquid looks about halfway up.” Separate quarter-, half- and three-quarter-height images tested the estimated bands. Opaque, absent and multiple vessels tested when to ask for a better view. A separate real photo of water beside a coffee cup exercised localization in clutter. These photographs and controlled images do not establish in-home measurement accuracy. |
| A fall while the conversation was open | In two runs, eight samples from the same labeled URFD clip `fall-20-cam0.mp4` opened a check-in and closed the ordinary conversation. The head returned within 2.2° of the forward direction both times. The microphone path recognized “I am okay” without the wake name and the check-in cleared. Stopping monitoring lowered the head and disabled the motors. |

The full Python run passed 237 tests and three subtests. Its 32 failures
matched the previous checkout by test name. The browser logic checks passed
227 monitoring and audio checks, 91 interaction checks, nine care checks and
three camera tests.

## Previous single-turn build and volume controls

These checks used a separate local Ziggy profile, the production browser
controls, local speech recognition and the physical Reachy Mini. Playback was
muted during the conversation and motion tests.

| Scenario | What happened |
| --- | --- |
| Brief names and quiet speech | At one-quarter digital amplitude, the earlier voice detector opened on 17 of 20 prerecorded samples. The updated detector opened on all 20. In a separate recognition check, the app correctly routed all 20 synthesized cases in English, Hindi and Spanish, including wrong names and unaddressed speech. |
| A greeting followed by a question | After “Hi Ziggy” and a pause, the app answered “What is two plus three?” with five. It ignored a subsequent unaddressed question. **Ask one question without the name** also produced the answer and then released the microphone. Another tab could not use the invitation. |
| Someone speaks and moves | The actual head turned in both directions as the test changed the reported microphone bearing during speech. When the test supplied no bearing, the local camera fallback turned toward one clearly visible face placed first on one side and then the other. It held the front view when two faces were visible. The directional input and public photo were controlled test inputs. |
| A fall during a conversation | With the head turned, eight samples from the labeled URFD recording `fall-20-cam0.mp4` went through the normal observer and opened a check-in. The head returned to the front and “I am okay” cleared it through the typed safety reply. This was one regression case. |
| Speaker levels | The browser set the Mac Studio speaker to 18% and Reachy to 14%, then muted each independently. Each device reported its new level and the other retained its setting. |

The physical head took 1.75 seconds to return from 8.73° left and 1.72
seconds from 12.63° right. Both finished within 1° of front. During the
fall check-in the head returned to within 1.2° of front. Opening the
one-question microphone and remaining silent kept the resting motors off.
An addressed audio-only conversation raised the head, turned it toward a
controlled bearing and released the motors after the exchange.

The 38 focused software tests and three subtests passed. The browser suites
passed 227 monitoring and audio checks, 91 interaction checks, nine care
checks and three camera tests. The full Python suite passed 231 tests and
three subtests. The same 32 cases failed as on the prior Ziggy checkout.

## Follow-up review

Opening the Ziggy bookmark in a second Chrome tab reproduced a monitoring
failure. In seven seconds, the second tab sent 33 requests to switch off the
first tab's safety review. Both tabs also requested the same announcement, and
the second playback interrupted the first. With the fix, the monitoring tab
enabled safety once, the second tab made zero requests to disable it, and the
two requests produced one playback. The head stayed upright.

With the companion renamed Maple, the live model answered “My name is Maple.”
Before the change it answered “I am the local assistant in VLM Lab.” A separate
hardware repeat used a recorded fall and Reachy's physical speaker and
microphone. Reassurance closed the incident, a request for help raised a local
alert, and silence raised a local alert after the second prompt.

Hardware-free checks also cover a missed antenna gesture, loss of head
support during a gesture, incomplete position readings before motor release,
and an Ethernet interruption while returning to rest. The Ethernet interruption
was simulated. The app released monitoring ownership immediately and completed
the return to rest when the simulated connection recovered.

Switching to another tab in the same Chrome window exposed a separate problem.
The browser paused the preview's drawing callbacks even though new video was
arriving over Ethernet. Ziggy mistook this for camera loss and lowered the head
after about four seconds. Ziggy now checks decoded camera frames directly and
retains just the latest one for each selected camera.

In a 3-minute-40-second repeat with the monitoring tab hidden, Reachy stayed
upright. The camera continued delivering around 30 frames per second. The
test runner supplied images from four timed URFD recordings to the normal safety queue.
Both falls opened check-ins (4.15 and 6.72 seconds from clip start) and both
ordinary clips stayed quiet. A foreground repeat on the final camera code
played those four clips at original speed through a test camera. The same two
falls opened check-ins (4.60 and 6.95 seconds), and the ordinary clips stayed
quiet again. A further 6-minute-55-second hidden-tab repeat put a fall after
six minutes in the background. Both falls opened check-ins again, both
ordinary activities stayed quiet, and the head stayed up through all 82
status checks. These four clips were already in the 48-clip set below.

In a separate test, we deliberately stopped supplying frames while the fixed
camera track stayed connected. Monitoring stopped
after 2.99 seconds, showed a camera warning and confirmed the head at rest with
motors off after 6.87 seconds.

The optional Desk Pro initially failed to open in the long-running test
browser. macOS and a fresh Chrome session both received its video. Restarting
only the test browser restored the two-camera setup. During a 17.7° left turn
and return, the Desk Pro delivered 655 frames and Reachy delivered 656 in
21.86 seconds, about 30 fps each. Every frame sampled for safety carried the
fixed-camera label. This tested routing and continuity. The runner replaced
room images with a blank image before model inference.

On the physical robot, two more start/stop cycles raised the head within 0.2°
of center on both axes and released the motors after each stop. Scanning left
and right, glancing down, nodding, moving the antennas, and revisiting a saved
left-hand view all completed. In this repeat, the largest reading just after
an action was 1.52° from center in yaw and 0.87° in pitch.
With the optional floor follow-up enabled, Ziggy reviewed the downward view
after the app marked the first check-in delivered. The head came back to
0.59° yaw and −0.40° pitch, and the typed reassurance closed the incident.
The robot speaker was muted for this repeat.

The original 60 synthesized name-and-speech tests also passed again. In a
separate 18-file test with a second English voice mixed in, all six clean
cases passed, all six passed when the second voice was 6 dB quieter, and five
of six passed when both were equally loud. The miss was an addressed request.
All nine unaddressed examples stayed quiet. The local speech recognizer misheard
Ziggy's name in short standalone Spanish and Hindi greetings. In both
languages it recognized the address when the speaker included the question in
the same breath. These were synthesized voices.

With the optional profile interview open, a synthesized Spanish “Necesito
ayuda” raised a local alert. An unrelated “yes” left the check-in open. The
recognizer misheard a short synthesized Hindi reassurance (“मैं ठीक हूँ”),
so the check-in stayed open. Typing the same Hindi reply cleared it. The
interview remained available in both trials.

### Continuous recorded-video check

For 51.7 minutes, the actual Ziggy browser monitored a test camera that played
the RGB half of 48 labeled URFD recordings at their original speed. Reachy's
own camera stayed connected on Ethernet and delivered 30.0 decoded frames per
second. The browser used its normal sampler, queue, local Gemma observer and
incident controller. These were recorded, staged activities. Each clip was
separated by 60 seconds of blank video. The test runner acknowledged any open
test incident after six seconds. Voice outcomes were tested separately.

| Measure | Result |
| --- | --- |
| Recorded falls that opened a check-in | 24 of 24 |
| Ordinary activities that opened a check-in | 13 of 24 |
| Clips correctly classified using the presence of a check-in | 35 of 48 (72.9%) |
| Time from clip start to the first check-in on detected falls | Median 5.06 s, range 2.90–8.14 s |
| Coverage | All 48 clips had reviewed frames. No queue faults, rejected frames or checks triggered by blank intervals. |

The observer often described bending forward, crouching, or lowering onto a
sofa in the ordinary clips that triggered a check-in. One ordinary clip opened
a second incident after the test runner acknowledged the first. These clips
measure sensitivity to staged activities. A daily interruption rate would
require longer recordings of ordinary life. The stopwatch starts when the clip
starts and ends when the app opens the check-in. It excludes speaker playback.

The clips were camera 0, numbers 06–19 and 21–30 in each class. The earlier
12-clip Ziggy check below used different numbers. [UR Fall Detection Dataset](https://fenix.ur.edu.pl/mkepski/ds/uf.html)

At the end of this review the JavaScript suites passed 224 monitoring-core,
91 browser-flow, nine care-interface and three camera checks. The focused
Python run passed 40 tests and three subtests for the robot, camera transport,
voice routing and safety ownership. The full Python suite passed 224 tests
and three subtests, with the same 32 test cases
failing on the starting Ziggy checkout. Those older failures include model
and policy expectations and unavailable replay fixtures.

## Initial feature checks

| Question | Test | Result |
| --- | --- | --- |
| Does it answer only when addressed? | 60 synthesized utterances, three configured names, English, Spanish and Hindi, sent through local speech recognition and the app's routing. | 24 addressed turns accepted, including four greetings. All 36 ordinary, wrong-name or reported-speech utterances were ignored. |
| Does renaming work across the physical room? | Mac speaker to Reachy's microphone. Asked the same arithmetic question without a name, with the current name, and after changing Ziggy to Nova. | 4/4 behaved as expected. Both addressed questions received the correct answer. The saved name survived a reload. Nearby conversation during a separate spoken reply added zero turns and the original playback completed. |
| Does the object finder recognize a named item? | 34 distinct COCO photographs. 16 have a matching annotation covering at least 4.5% of the image. The other 18 have no matching annotation. | 13/16 annotated items found and 16/18 negatives rejected, or 29/34 correct (85.3%). A negative counts as correct if the companion makes no current sighting claim. |
| Does it read only what is visible? | Four legible generated notices, one cropped notice, and a scene without paper. The score requires the expected date or room detail when readable. | 6/6. On the cropped page it asked for the whole page. |
| Does it remember a named viewpoint? | Establish a table reference, repeat the scene, then change the cup and add a book. | 3/3 expected outcomes. The hardware test separately confirmed that saving a left-hand view and asking about it later used the same physical viewing direction. |
| Does a fall open a check-in? | Six recorded URFD falls and six ordinary activities. The local safety model and incident controller reviewed the RGB camera view at about two frames per second. | 6/6 falls detected. 1/6 ordinary activities triggered a check-in. Median time from clip start to the first recorded check-in was 6.4 s on detected falls. |
| What happens after the check-in? | Replayed one recorded fall through the browser's normal safety queue three times. Reachy spoke the check-in. For two trials the Mac speaker supplied an answer to the robot's physical microphone. The third trial was silent. | “I'm okay” resolved the incident. “I need help” raised a local alert. Silence raised a local alert after the second check-in. A separate spoken request for help also raised a local alert without a wake name. |

## Hardware results

- Both output choices completed playback. Selecting the Mac Studio still used
  Reachy's microphone. Starting monitoring opened named listening when enabled.
  Stopping monitoring closed the listening session it had opened.
- The head reached 18.4° left, 17.6° right, and 12.9° down. A 6.3° nod and an
  antenna gesture were verified. Across eight actions, measured return yaw was
  within 0.70° of center and pitch within 0.56°. The head lowered to rest and
  switched its motors off. Independent room tasks also ended at rest.
- The live search checked the front, left and right views. It returned to center
  between looks. The Desk Pro simultaneously delivered fresh 1280 × 720 frames,
  tagged as the fixed monitoring view. The optional downward review ran after
  a delivered fall check-in and left the no-response escalation active.
- The microphone array reported the stationary test speaker straight ahead in
  six of eight readings. The remaining two returned no usable direction. The
  left/right actuator paths were exercised separately. Direction accuracy with
  people speaking from different seats still needs a room test.
- The robot supplied a live tilt reference. Tests covered invalid sensor data,
  angular differences, image shifts, unchanged views and low-detail frames.
  The robot was kept stationary during the tilt test.

## Interpretation and reproduction

The 12-clip fall replay is a small regression check. Its latency is measured
from clip start to incident creation on the Mac. Fall onset and first audible
sound are different timestamps. The object score evaluates one view per photo.
A scan can help when an item is off to the side, but an occluded item can still
be missed. The printed-document checks used clear generated text. They do not
establish accuracy for handwriting, real envelopes or fine print.

The test scripts require an isolated Ziggy instance. Set `ZIGGY_DATA_DIR` to a
separate directory before starting `Start-Ziggy.command`, and keep the working
app and any other test off port 8767. The scripts check that isolation flag.

| Runner | Inputs and scope |
| --- | --- |
| [evaluate_companion.py](evaluate_companion.py) | Pass `--isolated-test-data --coco <unpacked COCO128 directory> --output <local JSON path>`. Exercises the actual app model, document reader, memory and speech recognizer. Sampling seed 2718. [COCO128 dataset](https://docs.ultralytics.com/datasets/detect/coco128/) |
| [evaluate_falls.py](evaluate_falls.py) | Pass `--isolated-test-data --urfd <local exported-video directory> --output <local JSON path>`. Uses camera 0, clips 01–05 and 20 in each class. The export has depth on the left and RGB on the right. Uses up to eight samples per window with a two-frame overlap. [UR Fall Detection Dataset](https://fenix.ur.edu.pl/mkepski/ds/uf.html) |
| [verify_checkin.py](verify_checkin.py) | Requires the attached test browser, a Reachy speaker and microphone, and a Mac Studio speaker. Pass `--play-audio --clip <fall-20-cam0.mp4> --output <local JSON path>`. Temporarily feeds the recording into the browser while exercising the actual speaker, microphone, recognizer and incident controller. |

In the initial feature checks, the focused automated suite passed 78 checks.
The full Python suite passed 200
and had 32 failures. Running the same suite on the starting Ziggy commit
`ded0882` reproduced all 32 failure names. They include historical model and
safety-policy expectations and missing replay fixtures. The JavaScript
monitoring-core and care suites passed 224 and seven checks respectively. The
older browser mock suite stopped at its dataset-retrieval assertion on both
revisions. Physical browser tests used the Ziggy app's actual controls.
