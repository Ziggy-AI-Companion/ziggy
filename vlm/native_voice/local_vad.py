# Adapted from Pollen Robotics Reachy Mini Conversation App (Apache-2.0).
# Offline-only loader replaces network setup. See NOTICE.
import hashlib
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

_MODEL_REVISION = "7e30209a3e901f9842f81b225f3e93d8199902b1"
_MODEL_FILENAME = "silero_vad_16k_op15.onnx"
_MODEL_FILES = {
    _MODEL_FILENAME: (
        "src/silero_vad/data/silero_vad_16k_op15.onnx",
        "7ed98ddbad84ccac4cd0aeb3099049280713df825c610a8ed34543318f1b2c49",
    ),
    "LICENSE": ("LICENSE", "2e63e9a38b6e8fc0c7bc37ce174caca1862870856c6daf5697cfb785e925520b"),
}

class SileroVAD:
    """Detect speech in streaming 16 kHz mono PCM for listening reactions and barge-in ducking."""

    SAMPLE_RATE = 16000
    CHUNK_SAMPLES = 512
    MIN_SPEECH_SAMPLES = 2560  # 160 ms, ignores knocks and clicks
    SILENCE_SAMPLES = 6400  # 400 ms
    IDLE_RESET_SAMPLES = 8000  # 500 ms
    BARGE_IN_SILENCE_SAMPLES = 1024  # 64 ms

    def __init__(self, model_directory: Path) -> None:
        """Only open files installed manually in the Mac browser."""
        import onnxruntime as ort
        for filename, (_, checksum) in _MODEL_FILES.items():
            if hashlib.sha256((model_directory / filename).read_bytes()).hexdigest() != checksum:
                raise ValueError("Silero verification failed")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        model_path = model_directory / _MODEL_FILENAME
        self._session = ort.InferenceSession(str(model_path), sess_options=options, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self) -> None:
        """Clear speech state and buffered audio between microphone streams."""
        self._reset_model()
        self._pending = np.empty(0, dtype=np.float32)
        self._speaking = False
        self.speech_probability = 0.0
        self._silence_samples = 0
        self.barge_in_candidate = False
        self._barge_in_silence_samples = 0

    def _reset_model(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, 64), dtype=np.float32)
        self._idle_samples = 0
        self._speech_samples = 0

    def process(self, audio: NDArray[np.int16], sample_rate: int, *, detect_barge_in: bool = False) -> bool:
        """Return whether speech is active, holding through 400 ms of silence."""
        if sample_rate != self.SAMPLE_RATE:
            raise ValueError("Local VAD requires 16 kHz microphone audio")
        if not detect_barge_in:
            self.barge_in_candidate = False
            self._barge_in_silence_samples = 0
        self._pending = np.concatenate((self._pending, audio.reshape(-1).astype(np.float32) / 32768.0))
        offset = 0
        while self._pending.size - offset >= self.CHUNK_SAMPLES:
            chunk = self._pending[offset : offset + self.CHUNK_SAMPLES].reshape(1, -1)
            model_input = np.concatenate((self._context, chunk), axis=1)
            probability, state = self._session.run(
                None,
                {"input": model_input, "state": self._state, "sr": np.array(self.SAMPLE_RATE, dtype=np.int64)},
            )
            self._state = np.asarray(state, dtype=np.float32)
            self._context = chunk[:, -64:].copy()
            speech_probability = float(np.asarray(probability).item())
            self.speech_probability = speech_probability
            if detect_barge_in:
                if speech_probability >= 0.6 or (self.barge_in_candidate and speech_probability >= 0.45):
                    self.barge_in_candidate = True
                    self._barge_in_silence_samples = 0
                elif self.barge_in_candidate:
                    self._barge_in_silence_samples += self.CHUNK_SAMPLES
                    if self._barge_in_silence_samples >= self.BARGE_IN_SILENCE_SAMPLES:
                        self.barge_in_candidate = False
                        self._barge_in_silence_samples = 0
            if speech_probability >= 0.5:
                self._idle_samples = 0
                self._silence_samples = 0
                self._speech_samples += self.CHUNK_SAMPLES
                if self._speech_samples >= self.MIN_SPEECH_SAMPLES:
                    self._speaking = True
            elif self._speaking:
                self._silence_samples += self.CHUNK_SAMPLES
                if self._silence_samples >= self.SILENCE_SAMPLES:
                    self._speaking = False
                    self._silence_samples = 0
                    self._reset_model()
            else:
                self._speech_samples = 0
                self._idle_samples += self.CHUNK_SAMPLES
                if self._idle_samples >= self.IDLE_RESET_SAMPLES:
                    self._reset_model()
            offset += self.CHUNK_SAMPLES
        self._pending = self._pending[offset:].copy()
        return self._speaking
