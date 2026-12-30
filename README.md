# Ziggy

**A private, multilingual AI companion for older adults and people who are blind or have low vision.**

[Read Alisha Singh’s article on Medium][article] · [Watch the two-minute home demo][video] · [Explore the V3 code][v3] · [View the release][release]

My grandmother is blind. I wanted her to be able to hold up a letter and ask, “What does this say?” in Hindi without having to find her phone or aim its camera. That idea grew into a companion that speaks Hindi, English, Spanish, French and German.

Once set up, **all five features work offline**. There’s no smartphone app to navigate, screen to read, button to press or cloud AI subscription to buy. In the bedroom setup, an Ethernet cable connects the robot to a computer in the room. Both can keep working when Wi-Fi goes down.

## Five ways to use Ziggy

| Use case | What you can say or do | What happens |
| --- | --- | --- |
| **Personal companion** | “Can we talk in Hindi?” | Ziggy answers aloud and remembers the conversation for follow-ups. While it’s awake, you can speak without repeating a wake word. |
| **Document reader** | Hold up a letter and ask, “What does this say?” | Ziggy asks the robot to hold still, summarizes the page and can answer “Who was it addressed to?” using the same photo. |
| **Daily reminders** | “Remind me to call Grandma tomorrow at 5 p.m.” | Ziggy repeats the details and asks for confirmation. Once you say yes, it saves the one-time or recurring reminder and updates the dashboard. |
| **Safety monitor** | Ziggy can ask “Are you okay?” if it sees a possible fall. | “I’m okay” clears the check-in. A request for help, even out of camera view, or continued silence after repeated prompts can trigger a local test alert. |
| **Object finder** | “Can you help me find my orange water bottle?” | Reachy looks ahead, left and right. Ziggy compares the views and describes a landmark, such as “on the chair next to the bed.” |

**Alerts are simulated.** This prototype can miss a fall or raise a false alarm. It cannot contact emergency services.

## Functional architecture

Ziggy is the **Python application** that coordinates the models, keeps track of reminders and safety incidents, and decides which task needs attention. The models interpret what people say and what the camera sees. Reachy Mini’s existing onboard software handles tracking, gestures, motor control and speaker playback.

[![Ziggy connects local speech and vision models to five tasks. Reachy handles motion and playback. Only optional public lookups use Gemini.](docs/ziggy-architecture.png)](docs/ziggy-architecture.png)

[Full-size diagram](docs/ziggy-architecture.png) · [Scalable SVG](docs/ziggy-architecture.svg)

### How the components work together

1. **Hear and respond.** Silero detects speech and pauses. Whisper Small or Parakeet-TDT turns speech into text. Gemma 4 12B handles the conversation. Local text-to-speech generates the reply, which Reachy plays through its speaker. The V3 home setup uses Whisper Small for its Hindi recognition.
2. **Read a page.** Ziggy waits for the head and antennas to stop moving. [OpenCV selects the sharpest frame][camera] from a short burst. [Gemma reads the full photo][reader] and finishes the summary before Ziggy speaks. The photo stays in memory for up to five minutes for follow-ups. Say “Forget this letter” to clear it sooner. Double-check names and important details.
3. **Monitor the room.** Ziggy samples **about two frames per second** for the [video observer and safety monitor][observer]. The vision model reviews them in order to spot changes in posture. The home release uses Gemma 4 12B in a separate process for observation. NVIDIA Cosmos Reason1 7B was also tested as an observer. A sample every half second does not guarantee a check-in within half a second. In home tests, capturing a letter sometimes delayed visual checks by up to eight seconds.
4. **Act on a request.** Python checks the [local schedule][schedule] and gives an active safety check-in priority over a reminder. For a [room search][search], Ziggy requests a series of views from [Reachy’s controller][motion] and waits for each view to settle before asking Gemma to compare them.

Ziggy lets us swap models and devices independently. I tested local GPU inference on both a **Mac Studio** and an **NVIDIA DGX Spark**. The V3 login and dashboard launchers in this repository are for the configured Mac Studio.

## Privacy, guardrails and standby

- **Local by default.** Voice, camera images, letters and reminders are processed at home. If you enable live public lookups, Ziggy can send Gemini a limited query with a topic, city and date, for example to check the weather. That lookup needs internet access and may incur API charges. Room audio, images, documents and chat history stay local.
- **Limits on advice.** Ziggy can read a deadline or repeat a saved reminder. Its guardrails are designed to decline personal medical, financial and tax advice. Text in a letter is treated as content to read, never as permission to open a link.
- **“Ziggy, go to sleep.”** Reachy rests its head. Ordinary conversation and video monitoring, including fall detection, pause. Reminders continue, and the microphone listens locally for wake or help requests. **“Ziggy, wake up”** raises the head and resumes the conversation.
- **Disconnect completely.** The dashboard’s **Put Reachy to sleep** disconnects the camera and microphone. Use **Wake Reachy** on the dashboard to reconnect. Voice wake is unavailable while disconnected.

## Reviewing Native Ziggy V3

This private snapshot contains the **V3.0.0** application, tests and updated architecture. Start with [the V3 guide][setup] or [browse the source][v3]. The application and its integration tests match the locked home release. The development history, earlier branches and private settings stay separate.

For a read-only review, you can browse all the files on GitHub without starting a camera, microphone or robot. The setup notes below describe the home installation. A fresh checkout requires a separate local environment, models and hardware.

On the configured Mac, the dedicated Ziggy account starts the companion and opens the [local dashboard](http://127.0.0.1:8770/record-room) at login. Keep Reachy powered and connected by Ethernet. Only one session can control the robot at a time. For a manual session, sign out of the dedicated account and close the phone conversation app before using [Start V3][start] and [Stop V3][stop] from a prepared V3 checkout.

See the [startup, testing and rollback notes][setup] for prerequisites and limitations. In particular, the downward motion safeguard cannot prevent every contact. The checkout excludes model weights, local Python environments, private recordings and runtime logs. The launchers require a prepared Mac.

## Project history

- [V2 features][v2] and [V2 tests][v2tests]
- [Original application](vlm/README.md), [replay tools](live_fall_test/), [test ledger](test_cycle/index.html) and [backlog](BACKLOG.md)
- [Earlier evaluation results](reports/README.md) cover multiple builds. Use the [V3 test notes][setup] for the current release.

[article]: https://medium.com/@alisha5/meet-ziggy-a-robotic-ai-companion-for-older-adults-and-people-who-are-blind-or-visually-impaired-d46e54d9bca3
[video]: https://www.youtube.com/watch?v=waL6UNY89x0
[v3]: experiments/reachy-official/
[release]: https://github.com/Ziggy-AI-Companion/ziggy/releases/tag/nativeziggy-v3.0.0
[setup]: NATIVEZIGGY-V3.md
[start]: Start-Reachy-Local.command
[stop]: Stop-Reachy-Local.command
[v2]: NATIVEZIGGY-V2.md
[v2tests]: V2-TESTS.md
[camera]: experiments/reachy-official/document_camera.py
[reader]: experiments/reachy-official/page_reader.py
[observer]: experiments/reachy-official/observe.py
[schedule]: experiments/reachy-official/reminder_changes.py
[search]: experiments/reachy-official/room_search.py
[motion]: experiments/reachy-official/onboard.py
