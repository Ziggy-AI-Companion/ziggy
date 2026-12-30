# Adapted from Hugging Face speech-to-speech (Apache-2.0). Uses NumPy PCM on CPU. See NOTICE.
"""Audio and exact sample counts retained around one detected speech segment."""

from collections import deque

import numpy as np


class SpeechBuffer:
    """Subclasses call _reset_buffer() from reset_states() to create this state."""

    def _reset_buffer(self) -> None:
        self.triggered = False
        self.buffer: list[np.ndarray] = []
        self.prefix_buffer: list[np.ndarray] = []
        self.active_speech_samples = 0
        self.last_utterance_active_speech_samples = 0
        self._pre_speech_buffer: deque[np.ndarray] = deque()
        self._pre_speech_samples = 0

    @staticmethod
    def _num_samples(chunk: np.ndarray) -> int:
        return len(chunk[0]) if chunk.ndim == 2 else len(chunk)

    def _trim_pre_speech_buffer(self, keep_samples: int) -> None:
        keep_samples = max(0, keep_samples)
        while self._pre_speech_buffer and self._pre_speech_samples > keep_samples:
            first = self._pre_speech_buffer.popleft()
            count = self._num_samples(first)
            removed = min(count, self._pre_speech_samples - keep_samples)
            if removed < count:
                tail = first[:, removed:] if first.ndim == 2 else first[removed:]
                self._pre_speech_buffer.appendleft(tail)
            self._pre_speech_samples -= removed

    def _remember_pre_speech(self, chunk: np.ndarray, keep_samples: int) -> None:
        self._pre_speech_buffer.append(chunk)
        self._pre_speech_samples += self._num_samples(chunk)
        self._trim_pre_speech_buffer(keep_samples)

    def _begin_utterance(self, chunk: np.ndarray, active_samples: int) -> None:
        self.triggered = True
        self.prefix_buffer = list(self._pre_speech_buffer)
        self._pre_speech_buffer.clear()
        self._pre_speech_samples = 0
        self.buffer.append(chunk)
        self.active_speech_samples = active_samples

    def speech_buffer(self) -> list[np.ndarray]:
        return [*self.prefix_buffer, *self.buffer]

    def _end_utterance(self) -> list[np.ndarray]:
        spoken = self.speech_buffer()
        self.triggered = False
        self.last_utterance_active_speech_samples = self.active_speech_samples
        self.active_speech_samples = 0
        self.buffer = []
        self.prefix_buffer = []
        return spoken
