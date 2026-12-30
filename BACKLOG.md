# Feature and issue backlog

## Native Ziggy V2 home trial

Built on [Native Ziggy V1](NATIVEZIGGY.md). [Trial guide](NATIVEZIGGY-V2.md) · [Test results](V2-TESTS.md). Checked items passed software tests. The remaining items require home testing.

| ID | Goal | How we’ll know it works |
| --- | --- | --- |
| Z1 | Change reminders by voice | Ziggy reads the proposed change back, waits for confirmation, then updates the dashboard and schedule together. |
| Z2 | Request help from outside the camera’s view | With the microphone on, an explicit spoken request can raise one local simulated emergency alert without a visible person or a detected fall. |
| Z3 | Hold a conversation in Hindi | Ziggy understands spoken Hindi and replies naturally, including during reminders and safety check-ins. |
| Z4 | Sleep and wake by voice | Quiet the conversation and tracking while the microphone listens locally for wake and help. Preserve existing safety and reminder settings. |

### Z1 · Confirm before changing a reminder

V1 can read saved reminders. Asking it to add one currently directs the user to the profile. This extends the original F3 below.

- [x] Support adding, changing and canceling reminders by voice. Clarify missing details or which reminder the user means. Read back the action, label, time and repeat schedule.
- [x] Save only after an explicit yes to that proposal. A correction needs a new readback. A refusal, silence, interruption or expired request leaves the original schedule intact.
- [x] Confirm success only after saving. Check that the dashboard updates without a refresh, the change survives a restart and the reminder fires only once at the right time.
- [x] Keep medication reminders separate from treatment advice. A request to change a schedule never authorizes a dose recommendation.

### Z2 · Ask for help even when out of view

V1 already recognizes a short list of direct requests. In a local text-only check without camera frames, “I need help” and “Help me” triggered a simulated alert. “Ziggy, I need help” and “Please raise the emergency alarm” fell outside that list.

- [x] Keep the fast response to known requests. Recognize natural variations and mixed-language requests locally, including when no visual incident is open. A camera view or a second confirmation must not be required for a clear request.
- [x] Announce the simulated alert and show it on the dashboard. Repeated requests during one incident should keep that alert active. Never place a real call in these tests.
- [ ] Test from outside the frame with the microphone active, including during a spoken reply and with video paused. Check that “Help me find my glasses,” a quoted phrase, or Ziggy’s own voice does not raise an emergency alert. Verify a later, separate request still works.

### Z3 · Understand spoken Hindi and reply naturally

V1 produced audio from three written Hindi samples using the Mac’s Lekha voice. Its active speech recognizer, [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), does not list Hindi among its supported languages. A voice output test cannot establish conversational fluency.

- [x] Add a choice of Parakeet v3, Whisper Small Auto and Whisper Small Hindi. Verify the saved selection and test spoken Hindi commands with generated speech.
- [ ] Evaluate Hindi and English in one sentence with a person in the room. Check English and Spanish and compare response times using the same prompts.
- [ ] Test all five uses with a Hindi speaker. Include a reminder correction, “मुझे मदद चाहिए” (I need help) out of view, and “मैं ठीक हूँ” (I’m okay) during a check-in. Verify both the transcript and the action taken.
- [ ] Have a Hindi speaker judge clarity and naturalness. Record recognition errors, missed or false alerts and response times before describing Hindi support as fluent.

### Z4 · Voice standby

- [x] Verify standby and wake in English and Hindi. Ignore casual questions in standby and resume tracking after waking.
- [x] Keep direct requests for help available while quiet. Preserve the separate full sleep mode with the microphone off.
- [ ] Check wake from the bedside with real background sound. Test false wakes, normal speech after waking and a scheduled reminder while quiet.

## Original Guardian ledger

Recovered from the **Backlog** tab of the Guardian Safety Test Ledger supplied by Alisha. Original IDs, priorities, acceptance criteria and test requirements are preserved below.

[Open/download the HTML ledger](test_cycle/index.html) and choose **Backlog**. After downloading or opening the local copy, append `#backlog` to open that tab directly. GitHub displays HTML source rather than running this interactive page.

## Prioritized list

| ID | Type | Original priority | Item |
| --- | --- | --- | --- |
| I1 | Issue | P1 | Recover missed falls |
| I2 | Issue | P2 | Reduce interruptions during non-falls |
| F1 | Feature | 1 | Improve model and end-to-end app accuracy |
| F2 | Feature | 2 | Set up the person receiving care |
| F3 | Feature | 3 | Medication and timed reminders |
| F4 | Feature | 4 | Optional Gemini access for live information |

## Acceptance criteria and tests

### I1: Recover missed falls

**Acceptance:** A visible fall gets one local response. An unexplained descent prompts a check-in and a spoken reply resolves that incident.

**Functional test:** Replay missed falls, a second fall after reassurance, and an ordinary seated control. Verify badge, voice and incident ID.

**Performance test:** Matched held-out falls: measure recall, end-to-end success, duplicates and p95 time to alert; compare quiet controls and report synthetic clips separately.

### I2: Reduce interruptions during non-falls

**Acceptance:** Ordinary sitting, bending and exercise stay quiet; unrelated scenes do not become one imagined fall.

**Functional test:** Play sitting, bending, deliberate lying down and a scene change after a fall; verify no unrelated check-in.

**Performance test:** Measure non-fall false alerts and spoken interruptions by activity, plus fall recall on the same checkpoint.

### F1: Improve model and end-to-end app accuracy

**Acceptance:** Report observer recognition, reasoner decisions and delivered outcomes separately.

**Functional test:** Replay labeled fall and non-fall controls; verify how uncertainty, missed alerts and duplicate incidents are scored.

**Performance test:** Compare matched checkpoints on held-out clips: class-specific accuracy, unscored counts and median/p95 latency.

### F2: Set up the person receiving care

**Acceptance:** At first use, enter the person’s preferred name, medication and sleep schedules, and care notes. Review and edit the local profile later.

**Functional test:** Use a fictional profile; save, reopen and edit both schedules and notes. Verify edits survive restart and another profile cannot see them.

**Performance test:** Repeat setup, save and load under active monitoring; measure persistence errors and p95 time to save and reopen.

### F3: Medication and timed reminders

**Acceptance:** Create, change, cancel and acknowledge a reminder using a user-confirmed schedule.

**Functional test:** Create a medication reminder and a one-time reminder; verify delivery, acknowledgment, cancellation and restart without duplicate notifications.

**Performance test:** Replay scheduled reminders during video and speech; measure lateness, missed reminders and duplicate delivery, including time-zone changes.

### F4: Optional Gemini access for live information

**Acceptance:** An opt-in Gemini configuration can answer current news and weather with a current source and time. Safety monitoring stays local.

**Functional test:** Use a test credential through app setup; verify live weather/news, missing key, unavailable service and no transfer of camera or care-profile data.

**Performance test:** Measure response latency, freshness, API usage and fallback success; compare local safety latency while live queries are active.

## Status and provenance

- The original ledger defaults items to **Queued**. Work status and reviewer-entered results are stored in browser local storage; they are not embedded in the HTML or synchronized to GitHub. No completion status was inferred during this import.
- The embedded ledger seed is a historical November 9 checkpoint. For newer measured results, use [the evaluation summaries](reports/README.md).
- The combined 1,030-file result is an estimate across builds, not a full latest-build regression pass. Missed baseline detections remain unresolved.
- The optional Gemini feature is backlog only. No paid service, API use, credential configuration or purchase is authorized by importing it.
- The HTML was copied from the original workspace; the only import edit enables selecting a tab using the URL fragment. The original file was not modified.
- Original HTML SHA-256: `97ffa70cd5dabb537cf5de25a83d0d80174b02ecbded50bbd6974c53b7fcc82f`.
