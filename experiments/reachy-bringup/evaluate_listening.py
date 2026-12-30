"""Silent local speech regression using generated test audio, never the room microphone."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[2] / 'vlm'
sys.path.insert(0, str(ROOT))
os.environ.update(HF_HOME=str(ROOT / 'models/huggingface'), HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
from local_asr import decode_audio, transcribe
from companion import route_speech
from playback_filter import playback_matches, spectrum


def synthesize(phrase, voice):
    with tempfile.TemporaryDirectory() as temp:
        filename = Path(temp) / 'test.wav'
        subprocess.run(['/usr/bin/say', '-o', str(filename), '-v', voice,
                        '--data-format=LEI16@16000'], input=phrase.encode(), check=True)
        pcm = decode_audio(base64.b64encode(filename.read_bytes()))
    return np.pad(pcm, (3200, 2880))


def trials():
    for voice in ('Samantha', 'Rishi', 'Karen', 'Daniel', 'Moira', 'Tessa'):
        for label, text in [('direct','What is two plus three?'),
                            ('greeting','Hi Ziggy, what is two plus three?')]:
            yield label, text, voice, 'question'
    for text, voice in [('क्या आप हिंदी में बात कर सकते हैं?', 'Lekha'),
                        ('¿Cuánto es dos más tres?', 'Mónica'),
                        ('Read this letter.', 'Samantha'),
                        ('Where is my phone?', 'Rishi'),
                        ('Find the pillow.', 'Karen'),
                        ('And what about tomorrow?', 'Samantha')]:
        yield 'direct', text, voice, 'question'
    for text in ('Thank you.', 'Thanks for watching.', 'Coming up next.', 'Please subscribe.'):
        yield 'background', text, 'Samantha', 'ignored'
    for text in ('I need help.', "I'm okay.", 'I fell and need help.'):
        yield 'check-in', text, 'Samantha', 'safety'
    yield 'urgent', 'I need help.', 'Samantha', 'help'
    yield 'interrupt', 'What time is it?', 'Samantha', 'question'
    for text, voice in [('I am here. How can I help you?', 'Samantha'),
                        ('हाँ, मैं हिंदी में बात कर सकता हूँ। मैं आपकी कैसे मदद कर सकता हूँ?', 'Lekha'),
                        ('¿En qué puedo ayudarte?', 'Mónica')]:
        yield 'echo', text, voice, 'ignored'


def evaluate():
    for label, text, voice, expected in trials():
        audio = synthesize(text, voice)
        incident = {'id':'test', 'awaiting_response':True} if label == 'check-in' else None
        playback = ('हाँ, मैं हिंदी में बात कर सकता हूँ।' if label in ('background','interrupt') else
                    'Are you okay?' if incident else '')
        refs = []
        if label == 'echo':
            playback = text
            refs = [spectrum(audio)]
            # Synthetic attenuation, delay and noise. No loudspeaker is activated.
            audio = np.pad(.18*audio, (1220,0))
            audio += np.random.default_rng(112).normal(0,.001, audio.shape)
        start = time.perf_counter()
        result = transcribe(audio)
        matched = playback_matches(audio, refs)
        decision = route_speech(result['text'], 'Ziggy', incident, 'test' if incident else None,
                                playback, result['language'], uncertain=result.get('uncertain',False),
                                acoustic_echo=matched, follow_up=bool(playback))
        ok = decision['kind'] == expected
        print(json.dumps(dict(test=label, input=text, voice=voice, heard=result['text'], language=result['language'],
                              uncertain=result.get('uncertain',False), route=decision['kind'], acoustic_match=matched,
                              ms=round((time.perf_counter()-start)*1000,1), passed=ok),ensure_ascii=False),flush=True)
        yield ok


if __name__ == '__main__':
    results=list(evaluate())
    print(f'{sum(results)} of {len(results)} routed as expected',file=sys.stderr)
    sys.exit(0 if all(results) else 1)
