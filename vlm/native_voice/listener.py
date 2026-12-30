"""Streaming microphone analysis. This service can neither speak nor clear incidents."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect

from .local_vad import SileroVAD, _MODEL_FILENAME
from .vad_iterator import VADIterator

LOCAL_MODELS = Path(__file__).resolve().parents[1] / 'models' / 'native'
SILERO = LOCAL_MODELS / 'silero'


class FrameScore:
    """Share one local pass between Reachy's early reactions and HF turn endpointing."""

    def __init__(self, vad):
        self.vad = vad
        self.noise = .001
        self.candidate = False
        self.last_score = 0.

    def reset_states(self):
        if self.vad is not None:
            self.vad.reset()

    def __call__(self, samples, rate):
        if self.vad is not None:
            self.vad.process(samples, rate, detect_barge_in=True)
            self.candidate = self.vad.barge_in_candidate
            self.last_score = self.vad.speech_probability
        else:
            # Offline fallback while Silero is uninstalled. This is only an
            # activity hint. Cancelling speech still requires independent evidence.
            energy = float(samples.std()) / 32768
            floor = min(.022, max(.005, self.noise * 3))
            if energy < floor:
                self.noise += (.18 if energy < self.noise else .015) * (energy-self.noise)
            self.candidate = energy > max(.009, floor*1.5)
            self.last_score = .95 if energy > floor else 0.
        return np.float32(self.last_score)


class LocalListener:
    """Per-microphone state. No audio is saved or routed to the internet."""
    def __init__(self, vad=None):
        self.score = FrameScore(vad)
        self.iterator = VADIterator(self.score, speech_pad_ms=200, min_silence_duration_ms=480)
        self.speaking = False
        self.streak = 0
        self.sequence = 0

    def step(self, frame):
        if len(frame) != 1024:
            raise ValueError('Expected 512 signed mono samples')
        it = self.iterator
        self.sequence += 1
        clip = it(np.frombuffer(frame, dtype='<i2'))
        self.streak = self.streak + 1 if self.score.candidate else 0
        active = it.triggered and it.active_speech_samples >= 2048
        kind = 'input_audio_buffer.activity'
        if active and not self.speaking:
            kind = 'input_audio_buffer.speech_started'
        if clip and self.speaking:
            kind = 'input_audio_buffer.speech_stopped'
        self.speaking = active
        # Bound retained audio even when a fan or television never goes quiet.
        if len(it.buffer) >= 625:
            it.reset_states()
            self.speaking = False
            self.streak = 0
        return dict(type=kind, seq=self.sequence, speaking=self.speaking,
                    candidate=self.streak >= (1 if self.score.vad is not None else 2),
                    confident=self.streak >= 5 and self.score.vad is not None)


def open_listener():
    if (SILERO / _MODEL_FILENAME).is_file():
        try:
            return LocalListener(SileroVAD(SILERO))
        except Exception:
            logging.getLogger(__name__).warning('Offline Silero unavailable, using adaptive level detection')
    return LocalListener()


def register(app, port):
    @app.websocket('/api/native/listen')
    async def listen(ws: WebSocket):
        if (ws.headers.get('origin') not in {f'http://127.0.0.1:{port}', f'http://localhost:{port}'}
                or ws.headers.get('host') not in {f'127.0.0.1:{port}', f'localhost:{port}'}):
            await ws.close(code=1008)
            return
        await ws.accept()
        try:
            listener = await asyncio.to_thread(open_listener)
            await ws.send_json({'type': 'session.created', 'silero': listener.score.vad is not None})
            while True:
                packet = await asyncio.wait_for(ws.receive_bytes(), timeout=10)
                await ws.send_json(listener.step(packet))
        except WebSocketDisconnect:
            pass
        except (ValueError, KeyError, TimeoutError):
            await ws.close(code=1008)
