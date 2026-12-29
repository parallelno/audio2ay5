"""Two operating points: waveform DAC and low-bandwidth spectral synthesis."""

from itertools import combinations_with_replacement
from types import ModuleType
import warnings

import numpy as np

from chips import AY_CLOCK, LEVEL, PIT_CLOCK, RATE, SYNTH_RATES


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


FFT_SIZE = 8192
BIN_HZ = RATE / FFT_SIZE
ANALYSIS_BINS = 1344
# Favour the midrange without losing bass fundamentals or chasing treble hiss.
PITCH_WEIGHT = np.interp(np.arange(ANALYSIS_BINS) * BIN_HZ,
                         [0, 60, 200, 1000, 3500, 8200], [0.45, 0.7, 1, 1.15, 1, 0.45])


def peaks(spectrum: np.ndarray, count: int) -> list[tuple[float, float]]:
    """Rank actual peaks by audibility and support from their harmonics."""
    local = (spectrum[1:-1] > spectrum[:-2]) & (spectrum[1:-1] >= spectrum[2:])
    # Reject Hann side lobes and random peaks in broadband percussion.
    threshold = max(0.002, 0.035 * spectrum.max(), 4 * np.median(spectrum))
    bins = np.flatnonzero(local & (spectrum[1:-1] >= threshold)) + 1
    bins = bins[bins >= 6]
    if not len(bins):
        return []
    a, b, c = spectrum[bins-1], spectrum[bins], spectrum[bins+1]
    centers = bins + 0.5 * (c-a) / (2*b-a-c)
    # Require energy at the fundamental: never invent a subharmonic of a lone note.
    support = np.zeros_like(b)
    for harmonic in (2, 3, 4, 5):
        indices = np.rint(centers*harmonic).astype(int)
        valid = indices < len(spectrum)
        support[valid] += np.minimum(b[valid], spectrum[indices[valid]]) / harmonic
    weights = PITCH_WEIGHT[bins] * (1 + support/b)
    remaining = b.copy()
    voices = []
    for _ in range(count):
        k = int((remaining * weights).argmax())
        amp = remaining[k]
        if amp < threshold:
            break
        center = centers[k]
        voices.append((center * BIN_HZ, amp))
        remaining[np.abs(centers-center) < 5] = 0
        for h in (3, 5, 7, 9):
            remaining[np.abs(centers-center*h) < 3] -= amp / h
        remaining[remaining < threshold] = 0
    return voices


def spectra(padded: np.ndarray, hop: int, count: int, xp: ModuleType):
    def taper(size):
        window = np.hanning(size)
        return xp.asarray(window * (2 / window.sum()))

    long = taper(4096)
    short = taper(2048)
    windows = np.lib.stride_tricks.sliding_window_view(padded, 4096)[::hop]
    for start in range(0, count, 512):
        block = xp.asarray(windows[start:min(start+512, count)])
        sustained = xp.abs(xp.fft.rfft(block * long, FFT_SIZE, axis=1)[:, :ANALYSIS_BINS])
        attack = xp.abs(xp.fft.rfft(block[:, 1024:3072] * short, FFT_SIZE, axis=1)[:, :ANALYSIS_BINS])
        if xp is not np:
            sustained, attack = sustained.get(), attack.get()
        for wide, narrow in zip(sustained, attack):
            # Compare window energies after compensating for different FFT lobe widths.
            ratio = np.linalg.norm(narrow) / max(1e-10, np.sqrt(2) * np.linalg.norm(wide))
            blend = min(1.0, max(0.0, 2 * abs(ratio - 1) - 0.2))
            yield wide + blend * (narrow-wide), narrow


def assign(voices: list[tuple[float, float]], last: np.ndarray, free: set[int]):
    """Reserve close pitch matches before allocating newly appearing voices."""
    pending = voices[:len(free)]
    matches = sorted((abs(last[ch]-freq)/freq, i, ch)
                     for i, (freq, _) in enumerate(pending) for ch in free if last[ch])
    channels = {}
    for distance, i, ch in matches:
        if distance > 0.06:
            break
        if ch in free and i not in channels:
            channels[i] = ch
            free.remove(ch)
    for i, (freq, amp) in enumerate(pending):
        if i in channels:
            ch = channels[i]
            if abs(last[ch]-freq) < 0.004*freq:
                freq = last[ch]
        else:
            ch = min(free, key=lambda c: abs(last[c]-freq) / freq if last[c] else 0.3)
            free.remove(ch)
        yield ch, freq, amp


def synth(audio: np.ndarray, mode: str, xp: ModuleType = np, *, hz: int = 50) -> np.ndarray:
    if hz not in SYNTH_RATES:
        raise ValueError(f"Unsupported synth rate: {hz} Hz")
    hop = RATE // hz
    padded = np.pad(audio, (2048-hop//2, 2048+hop))
    chips = 1 if mode == "ay" else 2
    timer = mode == "dual-pit"
    frames = np.zeros(((len(audio)+hop-1)//hop, chips*11 + int(timer)), np.uint16)
    last = np.zeros(chips*3)
    for index, (spectrum, attack) in enumerate(spectra(padded, hop, len(frames), xp)):
        frame = frames[index]
        start = index * hop
        # Match dynamics to the short frame, not the overlapping FFT window.
        rms = np.mean(audio[start:start+hop] ** 2) ** 0.5
        frame[7:chips*11:11] = 63
        if timer:
            frame[-1] = 2  # ultrasonic idle
        if rms == 0:
            last.fill(0)
            continue
        voices = peaks(spectrum, chips*3 + int(timer))
        # Median band levels reject isolated pitched partials. Brighter attacks
        # need a faster noise clock than low, snare-like bursts.
        mid = np.median(attack[160:480])
        high = np.median(attack[480:])
        hiss = min(0.6*rms if voices else rms, 6*mid + 10*high)
        tonal = np.sqrt(rms*rms-hiss*hiss)
        gain = min(5.0, 3 * tonal / max(np.linalg.norm([v for _, v in voices]), 1e-9))
        if timer:
            for j, (freq, amp) in enumerate(voices):
                if 30 <= freq <= 330 and amp * gain >= 0.65:
                    frame[-1] = round(PIT_CLOCK / freq)
                    voices.pop(j)
                    break
        free = set(range(chips*3))
        if hiss > 0.008:
            ch = chips*3-1
            free.remove(ch)
            offset = (chips-1)*11
            frame[offset+6] = 12 if high > mid else 18 if high > mid*0.4 else 22
            frame[offset+7] = 31
            frame[offset+10] = np.abs(LEVEL - min(1, 3*hiss)*10000).argmin()
            last[ch] = 0
        for ch, freq, amp in assign(voices, last, free):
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
