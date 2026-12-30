"""Optional local voice backends. Never fetch an asset on import or on use."""
import atexit
import logging
import multiprocessing
import os
import threading
import time
import wave

from .listener import LOCAL_MODELS

log = logging.getLogger(__name__)
_parakeet = None


def recognize(audio, language):
    """Explicit English/Spanish trial only. Safety and auto language stay on Whisper."""
    global _parakeet
    model = LOCAL_MODELS / "parakeet"
    if not (model / 'install.json').is_file() or language not in ('en','es'):
        return None
    try:
        from mlx_audio.stt import load
        import mlx.core as mx
        if _parakeet is None:
            _parakeet = load(str(model), trust_remote_code=False)
        text = _parakeet.generate(mx.array(audio)).text.strip()
        if text:
            return {"language": language, "text": text[:1000], "recognizer": "parakeet"}
    except Exception:
        log.warning("Parakeet unavailable. Retrying with local Whisper.")
    return None


def _voice_worker(channel, folder):
    """This process owns its MLX stream. It never queues work on the observer."""
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    try:
        from mlx_audio.tts import load
        from scipy.signal import resample_poly
        import numpy as np
        model = load(str(folder), trust_remote_code=False)
        while True:
            if not channel.poll(300):
                return
            text, language = channel.recv()
            parts = []
            for result in model.generate(text=text, voice="serena", lang_code=language,
                                         max_tokens=480, temperature=.55):
                parts.append(resample_poly(np.asarray(result.audio).flatten(), 16000, result.sample_rate))
            pcm = np.concatenate(parts)
            if not 1600 < len(pcm) <= 960000 or not np.isfinite(pcm).all() or np.max(np.abs(pcm)) < .005:
                raise ValueError("Invalid speech")
            channel.send_bytes((np.clip(pcm, -1, 1)*30000).astype('<i2').tobytes())
    except (EOFError, BrokenPipeError):
        return
    except Exception:
        log.warning("Local voice could not generate a reply")
    finally:
        channel.close()


class DialogueVoice:
    def __init__(self):
        self.process = None
        self.channel = None
        self.lock = threading.Lock()

    def close(self):
        if self.channel:
            self.channel.close()
        if self.process and self.process.is_alive():
            self.process.terminate()
            self.process.join(.4)
            if self.process.is_alive():
                self.process.kill()
        self.channel = self.process = None

    def synthesize(self, text, language, target, cancel):
        folder = LOCAL_MODELS/"qwen_voice"
        if not (folder/'install.json').is_file() or not self.lock.acquire(blocking=False):
            return False
        try:
            cold = not self.process or not self.process.is_alive()
            if cold:
                self.close()
                ctx = multiprocessing.get_context('spawn')
                self.channel, child = ctx.Pipe()
                self.process = ctx.Process(target=_voice_worker, args=(child,folder), daemon=True)
                self.process.start()
                child.close()
            self.channel.send((text, language))
            deadline = time.monotonic() + (12 if cold else 4)
            while not self.channel.poll(.04):
                if cancel.is_set() or time.monotonic() > deadline:
                    self.close()
                    return False
            data = self.channel.recv_bytes(1920000)
            with wave.open(str(target),'wb') as f:
                f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                f.writeframes(data)
            return True
        except Exception:
            self.close()
            return False
        finally:
            self.lock.release()


dialogue = DialogueVoice()
atexit.register(dialogue.close)
