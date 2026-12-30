"""Compare overlapping microphone input with local Reachy output, entirely in memory."""
import numpy as np


def spectrum(signal):
    """Coarse spectral shape every 20 ms at 16 kHz. Discard waveform and absolute gain."""
    frames = len(signal) // 320
    if not frames:
        return np.empty((0, 30), dtype=np.float32)
    chunks = signal[:frames*320].reshape(frames, 320)
    power = np.abs(np.fft.rfft(chunks * np.hanning(320)))[:, 3:123] ** 2
    # 200 Hz bands and mild pre-emphasis distinguish a second talker from
    # the prompt, even when both voices are saying the same vowel in "okay".
    bands = np.sqrt(power.reshape(frames, 30, 4).sum(axis=2))
    bands *= np.sqrt(np.arange(1, 31))
    # Center each spectrum so broadband noise is not a good match.
    bands -= bands.mean(axis=1, keepdims=True)
    levels = np.linalg.norm(bands, axis=1, keepdims=True)
    bands /= np.maximum(levels, 1e-6)
    bands[levels[:, 0] < .02 * levels.max(initial=0)] = 0
    return bands.astype(np.float32)


def playback_matches(audio, references):
    """Only reject a sustained match covering almost all voiced input.

    Align across plausible speaker delay, including a partial sentence.
    Preserve a new question after a prompt, even if the clip includes its tail.
    """
    if not references:
        return False
    mic = spectrum(audio)
    voiced = np.flatnonzero(mic.any(axis=1))
    if len(voiced) < 16:
        return False
    for output in references:
        if len(output) < 16:
            continue
        # Cross-correlate bands independently. No microphone samples leave this call.
        scores = sum(np.correlate(output[:, i], mic[:, i], 'full') for i in range(mic.shape[1]))
        shift = int(scores.argmax()) - len(mic) + 1
        aligned = voiced[(voiced + shift >= 0) & (voiced + shift < len(output))]
        if len(aligned) < .90 * len(voiced):
            continue
        similarity = (mic[aligned] * output[aligned + shift]).sum(axis=1)
        if (similarity.mean() >= .79 and (similarity >= .68).sum() >= .78 * len(voiced)
                and (aligned[-1] >= voiced[-1]-3) and similarity[-6:].mean() >= .60):
            return True
    return False


def _cross(left, right):
    """FFT correlation at 16 kHz. Index len(right)-1 is zero delay."""
    size = len(left) + len(right) - 1
    n = 1 << (size - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(left, n) * np.fft.rfft(right[::-1], n), n)[:size]


def subtract_playback(mic, output):
    """Align the *played* waveform and remove only the predictable echo.

    The robot and the browser have different audio clocks. Estimate the delay
    from the audio, then fit a short, regularized room response. A fixed
    microphone mute window would lose the start of an overlapping answer.
    Return the input untouched if the correspondence is weak.
    """
    if min(len(mic), len(output)) < 1600:
        return mic
    # Emphasize consonants over periodic vowel harmonics for delay estimation.
    x = output[1:] - .92 * output[:-1]
    y = mic[1:] - .92 * mic[:-1]
    corr = _cross(y, x)
    peak = int(np.argmax(np.abs(corr)))
    delay = peak - len(x) + 1
    start, stop = max(0, delay), min(len(mic), len(output) + delay)
    if stop - start < 1600:
        return mic
    src = x[start-delay:stop-delay-1]
    energy = float(src @ src)
    if energy < 1e-6 or abs(corr[peak]) < .16 * np.sqrt(energy * float(y @ y)):
        return mic
    # A small ridge prevents overfitting the resident's unrelated speech.
    # Include reflections up to 6 ms after the dominant path.
    ref = np.zeros(len(mic), dtype=np.float64)
    ref[start:stop] = output[start-delay:stop-delay]
    taps = np.arange(-16, 97)
    center = len(ref) - 1
    autocorr = _cross(ref, ref)[center:center+len(taps)]
    autocorr[0] *= 1.004
    cross = _cross(mic, ref)[center+taps]
    impulse = np.linalg.solve(autocorr[np.abs(taps[:, None]-taps)], cross)
    predicted = np.convolve(ref, impulse)[16:16+len(mic)]
    residual = (mic - predicted).astype(np.float32)
    if residual @ residual > .95 * (mic @ mic):
        return mic
    return residual


def _has_voice(samples, original, floor):
    # Require sustained additional energy in the last 360 ms. A click,
    # a few unmodelled reflections, or steady DC should not stop playback.
    n = min(len(samples) // 320, 18)
    if n < 6:
        return False
    def rms(audio):
        return np.std(audio[-n*320:].reshape(n, 320), axis=1)
    level = rms(samples)
    return bool(np.count_nonzero((level >= floor) & (level > .27 * rms(original))) >= 6)


def should_interrupt(mic, output, *, check_in):
    """Short CPU-only probe while the existing microphone is already listening."""
    if not len(output):
        return False
    residual = subtract_playback(mic, output)
    # When there is no waveform lock, require stronger independent speech.
    floor = .0045 if check_in else .009
    if residual is mic:
        floor *= 1.65
    if not _has_voice(residual, mic, floor):
        return False
    return not playback_matches(residual, [spectrum(output)])


def prepare_for_asr(mic, references, waveforms):
    """Denoise before recognition. A mixed clip may still contain a real reply."""
    cleaned = mic
    for output in waveforms:
        cleaned = subtract_playback(cleaned, output)
    if cleaned is mic:
        return mic, playback_matches(mic, references)
    # A nearly silent residual is unreliable input for Whisper. Keep the
    # original as evidence of possible help, but disallow a positive clearance.
    if np.max(np.abs(cleaned), initial=0) < .008 or np.mean(cleaned**2) < .002**2:
        return mic, True
    return cleaned, playback_matches(cleaned, references)


def might_interrupt(mic, output):
    """A short candidate may soften a reply, never stop it or clear a check-in."""
    if len(mic) < 1600 or not len(output):
        return False
    residual = subtract_playback(mic, output)
    chunks = residual[-1600:].reshape(5, 320)
    return (np.count_nonzero(np.std(chunks, axis=1) > .008) >= 3
            and not playback_matches(residual, [spectrum(output)]))
