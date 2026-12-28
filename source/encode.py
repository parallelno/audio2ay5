"""Two operating points: waveform DAC and low-bandwidth spectral synthesis."""

from itertools import combinations_with_replacement
from types import ModuleType
import warnings

import numpy as np

from chips import AY_CLOCK, LEVEL, PIT_CLOCK, RATE


def backend(device: str) -> ModuleType:
    if device == "cpu":
        return np
    try:
        import cupy
    except (ImportError, OSError) as exc:
        reason = str(exc)
    else:
        try:
            if cupy.cuda.runtime.getDeviceCount():
                return cupy
            reason = "no CUDA device detected"
        except cupy.cuda.runtime.CUDARuntimeError as exc:
            reason = str(exc)
    if device == "gpu":
        raise RuntimeError(f"CUDA unavailable: {reason}")
    warnings.warn(f"CUDA unavailable: {reason}; using CPU", stacklevel=2)
    return np


def dac(audio: np.ndarray, mode: str, hz: int = RATE, xp: ModuleType = np) -> np.ndarray:
    channels = 3 if mode == "ay" else 6
    codes = np.array(list(combinations_with_replacement(range(16), channels)), dtype=np.uint16)
    sums, first = np.unique(LEVEL[codes].sum(axis=1), return_index=True)
    codes = codes[first]
    if channels == 6:
        # Balance the two chips rather than sending all large codes to chip 2.
        codes = codes[:, [0, 3, 5, 1, 2, 4]]
    timer = mode == "dual-pit"
    if timer:
        # Work in thirds of a DAC unit: one tick is 1000/3 or 200/3 units.
        # Spread the waveform across the timer and both AYs, then quantize
        # the remaining error jointly, including the timer's fractional part.
        period = PIT_CLOCK // hz
        step = 30000 // period
        best = np.full(210001, np.inf)
        lookup = np.zeros((len(best), 7), dtype=np.uint16)
        for ticks in range(1, period):
            total = 3 * sums + step * ticks
            cost = np.abs(total * period / 210000 - ticks)
            better = cost < best[total]
            idx = total[better]
            best[idx] = cost[better]
            lookup[idx, :6] = codes[better]
            lookup[idx, 6] = period + 1 - ticks
        sums = np.flatnonzero(np.isfinite(best))
        codes = lookup[sums]
    # The extremes of the logarithmic ladder are sparsely populated.
    # Use the dense region; fix zero at an exactly representable DC bias.
    center, span = {"ay": (8050, 7600), "dual": (16700, 13900),
                    "dual-pit": (64000, 50000)}[mode]
    bias = sums[np.searchsorted(sums, center)]
    boundaries = (sums[:-1] + sums[1:]) * 0.5
    out = np.empty((len(audio), codes.shape[1]), dtype=np.uint16)
    boundaries = xp.asarray(boundaries)
    codes = xp.asarray(codes)
    batch = RATE if xp is np else 2**20
    for start in range(0, len(audio), batch):
        block = xp.asarray(audio[start:start+batch])
        indices = xp.searchsorted(boundaries, int(bias) + span * block)
        result = codes[indices]
        out[start:start+len(block)] = result if xp is np else result.get()
    return out


def peaks(spectrum: np.ndarray, count: int) -> list[tuple[float, float]]:
    """Greedily fit square-wave partials, interpolating between FFT bins."""
    remaining = spectrum.copy()
    remaining[:6] = 0
    remaining[-2:] = 0
    voices = []
    for _ in range(count):
        k = int(remaining.argmax())
        amp = remaining[k]
        if amp < 0.002:
            break
        a, b, c = remaining[k-1:k+2]
        delta = 0.5 * (c-a) / max(2*b-a-c, 1e-12)
        center = k + delta
        voices.append((center * RATE / 8192, amp))
        remaining[k-5:k+6] = 0
        for h in (3, 5, 7, 9):
            j = round(center * h)
            remaining[j-2:j+3] -= amp / h
    return voices


def spectra(padded: np.ndarray, hop: int, count: int, xp: ModuleType):
    window = np.hanning(4096)
    scale = window.sum() / 2
    taper = xp.asarray(window)
    windows = np.lib.stride_tricks.sliding_window_view(padded, len(window))[::hop]
    for start in range(0, count, 512):
        block = xp.asarray(windows[start:min(start+512, count)])
        batch = xp.abs(xp.fft.rfft(block * taper, 8192, axis=1)[:, :1344]) / scale
        yield from (batch if xp is np else batch.get())


def synth(audio: np.ndarray, mode: str, xp: ModuleType = np, *, hz: int = 50) -> np.ndarray:
    if hz not in (50, 100):
        raise ValueError("Synth requires 50 or 100 Hz")
    hop = RATE // hz
    padded = np.pad(audio, (2048-hop//2, 2048+hop))
    chips = 1 if mode == "ay" else 2
    timer = mode == "dual-pit"
    frames = np.zeros(((len(audio)+hop-1)//hop, chips*11 + int(timer)), np.uint16)
    last = np.zeros(chips*3)
    for index, spectrum in enumerate(spectra(padded, hop, len(frames), xp)):
        frame = frames[index]
        start = index * hop
        voices = peaks(spectrum, chips*3 + int(timer))
        # Match dynamics to the short frame, not the overlapping FFT window.
        rms = np.mean(audio[start:start+hop] ** 2) ** 0.5
        energy = np.linalg.norm(spectrum)
        flatness = np.median(spectrum[300:]) / max(spectrum.max(), 1e-9)
        hiss = min(1.0, 12 * flatness) * rms if energy else 0
        gain = min(5.0, 3 * rms / max(np.linalg.norm([v for _, v in voices]), 1e-9))
        if timer:
            frame[-1] = 2  # ultrasonic idle
            for j, (freq, amp) in enumerate(voices):
                if 30 <= freq <= 330 and amp * gain >= 0.65:
                    frame[-1] = round(PIT_CLOCK / freq)
                    voices.pop(j)
                    break
        free = set(range(chips*3))
        for i in range(chips):
            frame[i*11+7] = 63
        if hiss > 0.008:
            ch = chips*3-1
            free.remove(ch)
            offset = (chips-1)*11
            frame[offset+6] = int(np.clip(22 - flatness * 100, 2, 28))
            frame[offset+7] = 31
            frame[offset+10] = np.abs(LEVEL - min(1, 3*hiss)*10000).argmin()
            last[ch] = 0
        for freq, amp in voices[:len(free)]:
            ch = min(free, key=lambda c: abs(last[c]-freq) / freq if last[c] else 0.3)
            free.remove(ch)
            last[ch] = freq
            offset, slot = divmod(ch, 3)
            offset *= 11
            period = round(AY_CLOCK / (16 * freq))
            frame[offset+2*slot:offset+2*slot+2] = period & 255, period >> 8
            frame[offset+7] -= 1 << slot
            frame[offset+8+slot] = np.abs(LEVEL - amp*gain*10000).argmin()
        for ch in free:
            last[ch] = 0
    return frames
