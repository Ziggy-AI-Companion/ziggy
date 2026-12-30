"""Bounded, conversation-only attenuation for Reachy's file playback."""
import logging
import threading

log = logging.getLogger(__name__)


class ReplyVolume:
    """Serialize with the browser slider and never undo a manual change.

    The robot plays uploaded WAVs, so it has no per-file volume envelope.
    Only hold one snapshot, guarded by playback identity and a short timer.
    """
    def __init__(self, read, write, delay=.55):
        self.lock = threading.RLock()
        self.read, self.write, self.delay = read, write, delay
        self.owner = self.timer = None
        self.saved = self.lowered = None

    def _forget(self):
        if self.timer:
            self.timer.cancel()
        self.owner = self.timer = self.saved = self.lowered = None

    def _expire(self, owner, seconds, retries):
        self.timer = threading.Timer(seconds, self.restore, args=(owner, retries))
        self.timer.daemon = True
        self.timer.start()

    def duck(self, owner):
        with self.lock:
            if self.owner is not None or owner.poll() is not None:
                return False
            try:
                saved = self.read()
                if saved < 12 or owner.poll() is not None or (
                        hasattr(owner, '_cancel') and owner._cancel.is_set()):
                    return False
                self.saved = saved
                self.lowered = round(saved * .55)
                self.owner = owner
                self._expire(owner, self.delay, 3)
                self.write(self.lowered)
                return True
            except Exception:
                log.warning("Temporary speaker attenuation unavailable")
                return False

    def restore(self, owner, retries=3):
        with self.lock:
            if self.owner is None or self.owner is not owner:
                return
            try:
                # A manual adjustment on the robot wins over an old snapshot.
                if self.read() == self.lowered:
                    self.write(self.saved)
            except Exception:
                log.warning("Could not restore the previous Reachy volume")
                if retries:
                    if self.timer:
                        self.timer.cancel()
                    self._expire(owner, .35, retries-1)
                    return
            self._forget()

    def slider(self, percent, control):
        with self.lock:
            if percent is None and self.owner is not None:
                return self.saved
            result = control(percent)
            if percent is not None:
                self._forget()
            return result
