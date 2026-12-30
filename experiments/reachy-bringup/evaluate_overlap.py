"""Offline acoustic stress test. No speaker, robot, microphone or network required.

Generate two voices separately, then mix a delayed and reflected prompt with
a quieter answer. Compare the same input with waveform subtraction off and
on. Use the same spectral check and real check-in router in both runs.
"""
from collections import Counter
from functools import lru_cache
import os
from pathlib import Path
import tempfile
import time

import numpy as np

from evaluate_listening import synthesize, spectrum
from playback_filter import should_interrupt


@lru_cache(None)
def voice(text, name):
    # Remove just the evaluation helper's extra padding.
    data = synthesize(text, name)[3200:-2880]
    return data / np.sqrt(np.mean(data**2))


def scenarios():
    question = voice('Are you okay?', 'Samantha')
    for delay, strength in ((.075, .014), (.135, .027)):
        reference = (question * .08).astype('f')
        echo = question * strength
        # Three reflections, a little compression and broadband microphone noise.
        echo = np.convolve(echo, np.r_[1., np.zeros(12), -.29, np.zeros(49), .14, np.zeros(138), .08])
        echo = .22 * np.tanh(echo / .22)
        echo = np.pad(echo, (int(delay*16000), 0))
        for name in ('Rishi', 'Karen', 'Daniel'):
            for text, expected in [("I'm okay.", 'okay'), ('I need help.', 'help'),
                                   ('I am not okay.', 'help'), ('', 'ignored')]:
                onset = int(16000 * (.15 + delay))
                spoken = voice(text,name) * .011 if text else np.zeros(1)
                mic = np.zeros(max(len(echo), onset+len(spoken))+3200, dtype='f')
                mic[:len(echo)] += echo
                mic[onset:onset+len(spoken)] += spoken
                seed = 390 + len(text) + len(name) + int(strength*1000)
                mic += np.random.default_rng(seed).normal(0, .00055, mic.shape)
                yield name, text, expected, strength, reference, mic, onset


def score(app, folder, ref, mic, reduce):
    from safety import SafetyController
    app.safety = SafetyController(folder/'events.json')
    incident = app.safety_simulate()['incident']
    now = time.time()
    app.speech_echo[:] = [dict(text='Are you okay?', start=now-3, end=now, features=[spectrum(ref)],
                               playback_pcm=[ref] if reduce else [])]
    app.state.update(phase='transcribing', error=None, result=None)
    app.transcribe_worker(mic, 'auto', incident['id'], now, now-2)
    if app.state['phase'] != 'ready':
        raise RuntimeError(app.state['error'])
    result = app.state['result']
    return result.get('applied', result['kind'])


def run(folder):
    os.environ.update(ZIGGY_DATA_DIR=str(folder), ZIGGY_REACHY_HOST='127.0.0.1')
    import app
    app.metrics = lambda _: None
    correct, total = Counter(), Counter()
    for name, text, expected, strength, ref, mic, onset in scenarios():
        # Don't truncate this replay when interruption succeeds. Require the
        # filter to handle a full echo even if the physical device stops late.
        stop = next((k for k in range(4800,len(ref),1600) if should_interrupt(
            mic[max(0,k-7680):k],ref[:k+1280],check_in=True)),None)
        label = 'interruption' if text else 'echo allowed to finish'
        total[label] += 1
        if (text and stop and stop>onset) or (not text and not stop):
            correct[label] += 1
        else:
            print('CHECK', label, name, text, strength, stop, flush=True)
        for mode in ('without subtraction', 'filtered'):
            result = score(app, folder, ref, mic, mode=='filtered')
            key = mode+' '+expected
            total[key] += 1
            if result==expected:
                correct[key] += 1
            elif mode=='filtered':
                print('CHECK', mode, name, text, strength, 'got',result, flush=True)
    for key in sorted(total):
        print(key,correct[key],'/',total[key])
    return all(correct[k]==n for k,n in total.items() if not k.startswith('without'))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as d:
        raise SystemExit(0 if run(Path(d)) else 1)
