"""Experimental batched spectral fitting for the TurboSound floppy."""
from itertools import islice

import numpy as np

from chips import AY_CLOCK, LEVEL, PIT_CLOCK, RATE, SYNTH_RATES
from encode import ANALYSIS_BINS, BIN_HZ, PITCH_WEIGHT, assign, spectra


def dictionary(xp):
    """Magnitude model for each legal AY divider, including odd partials."""
    periods = xp.arange(1, 4096, dtype=xp.float32)[:, None]
    fundamental = AY_CLOCK / (16 * BIN_HZ * periods)
    bins = xp.arange(ANALYSIS_BINS, dtype=xp.float32)
    # Nearest odd harmonic, broadened to approximate the analysis window.
    harmonic = 1 + 2 * xp.floor(bins / (2 * fundamental))
    distance = bins - harmonic * fundamental
    return xp.exp(-0.25 * distance**2) / harmonic


def timer_pair(periods, valid, projection, gram, timers):
    """Choose fixed-level bass and melody together, including either timer idle."""
    freq = AY_CLOCK / (16 * periods)
    valid = valid & (freq >= 40) & (freq <= 1200)
    # Score the pair against the same residual as the AY voices. The cross
    # term penalizes explaining the same harmonics with both timers.
    benefit = 2*projection - np.diagonal(gram, axis1=1, axis2=2)
    score = np.pad(benefit[:, :, None] + benefit[:, None, :] - 2*gram,
                   ((0, 0), (0, 1), (0, 1)))
    score[:, :-1, -1] = benefit
    score[:, -1, :-1] = benefit
    score[:, :-1, :-1] = np.where(freq[:, :, None] < 0.96*freq[:, None, :],
                                  score[:, :-1, :-1], -np.inf)
    score[:, :-1, :] = np.where((valid & (freq <= 330))[:, :, None],
                                score[:, :-1, :], -np.inf)
    score[:, :, :-1] = np.where(valid[:, None, :], score[:, :, :-1], -np.inf)
    # Require a stronger attack than continuation. Keep the previous pitch
    # across small FFT shifts, including over batch boundaries.
    norm = np.diagonal(gram, axis1=1, axis2=2)
    chosen = np.empty((len(freq), 2), np.int32)
    divisors = np.full((len(freq), 2), 2, np.uint16)
    for i, pair in enumerate(score):
        distance = np.abs(timers[:, None] / freq[i] - 1)
        hold = distance < 0.05
        pair[:-1, :] += (norm[i] * np.where(hold[0], 0.24, -0.20))[:, None]
        pair[:, :-1] += norm[i] * np.where(hold[1], 0.24, -0.30)
        chosen[i] = divmod(int(pair.argmax()), pair.shape[1])
        for ch, index in enumerate(chosen[i]):
            if index == len(freq[i]):
                timers[ch] = 0
            else:
                if distance[ch, index] >= 0.006:
                    timers[ch] = freq[i, index]
                divisors[i, ch] = round(PIT_CLOCK/timers[ch])
    return chosen, divisors


def fit_batch(xp, atoms, spectra_block, target_level, timers, timer_level, noise):
    """Greedy pursuit followed by a second pass that refits each voice."""
    x = xp.asarray(spectra_block, dtype=xp.float32)
    weight = xp.asarray(PITCH_WEIGHT, dtype=xp.float32)
    local = (x > xp.roll(x, 1, axis=1)) & (x >= xp.roll(x, -1, axis=1))
    local[:, :6] = False
    local[:, -1] = False
    floor = xp.maximum(0.002, xp.maximum(x.max(1)*0.035, 4*xp.median(x, axis=1)))
    rank = xp.where(local & (x >= floor[:, None]), x*weight, 0)
    rows = xp.arange(len(x))
    r = rows[:, None]
    peaks = xp.argsort(-rank, axis=1)[:, :20]
    valid = rank[r, peaks] > 0
    peaks = xp.clip(peaks, 1, ANALYSIS_BINS-2)
    a, b, c = x[r, peaks-1], x[r, peaks], x[r, peaks+1]
    centers = peaks + 0.5*(c-a)/xp.maximum(2*b-a-c, 1e-10)
    periods = xp.rint(AY_CLOCK/(16*BIN_HZ*xp.maximum(centers, 1))).clip(1, 4095).astype(xp.int32)
    duplicates = periods[:, :, None] == periods[:, None, :]
    valid &= ~xp.tril(duplicates, k=-1).any(axis=2)
    basis = atoms[periods-1] * weight
    # With G = B B' and p = B target, the marginal decrease in weighted
    # squared error from adding amplitude v at pitch j is 2v p[j] - v² G[j,j].
    gram = basis @ basis.transpose(0, 2, 1)
    norm = xp.diagonal(gram, axis1=1, axis2=2)
    scale = xp.asarray(target_level, dtype=xp.float32) / xp.maximum(
        xp.linalg.norm(b[:, :6]*valid[:, :6], axis=1), 1e-8)
    projection = (basis @ (x*weight)[:, :, None])[:, :, 0] * scale[:, None]
    levels = xp.asarray(LEVEL/10000, dtype=xp.float32)
    selected = []
    used = xp.zeros_like(valid)
    divisors = None
    if timers is not None:
        ratio = timer_level / np.maximum(target_level, 1e-8)
        inputs = (periods, valid, projection*xp.asarray(ratio[:, None]), gram)
        if xp is not np:
            inputs = tuple(a.get() for a in inputs)
        chosen, divisors = timer_pair(*inputs, timers)
        for index in xp.asarray(chosen).T:
            active = index < valid.shape[1]
            pitch = xp.minimum(index, valid.shape[1]-1)
            used[rows, pitch] |= active
            projection -= gram[rows, pitch] * active[:, None]
        # Don't mute the remaining notes when fixed-level timers exceed
        # the short-frame energy budget. Keep their residual fit instead.
        target_level = np.sqrt(np.maximum(0, target_level**2 - (divisors != 2).sum(1)))
    for step in range(12):
        if step >= 6:
            old, vol = selected.pop(0)
            projection += gram[rows, old] * levels[vol, None]
            used[rows, old] &= vol == 0
        gain = 2*projection[:, :, None]*levels - norm[:, :, None]*levels**2
        gain = xp.where((valid & ~used)[:, :, None], gain, 0)
        best = gain.reshape(len(x), -1).argmax(1)
        pitch, vol = best // 16, best % 16
        if timers is not None and step % 6 == 5:
            vol = xp.where(xp.asarray(noise), 0, vol)
        used[rows, pitch] |= vol != 0
        projection -= gram[rows, pitch] * levels[vol, None]
        selected.append((pitch, vol))
    pitches, volumes = (xp.stack(items, axis=1) for items in zip(*selected))
    # Restore short-frame dynamics lost when a diffuse spectrum projects
    # weakly onto the square-wave model.
    amplitudes = levels[volumes]
    correction = xp.asarray(target_level) / xp.maximum(xp.linalg.norm(amplitudes, axis=1), 1e-8)
    if timers is not None:
        correction = xp.where(xp.asarray((divisors != 2).any(1)), xp.maximum(1, correction), correction)
    adjusted = amplitudes * xp.minimum(correction, 2)[:, None]
    volumes = xp.abs(adjusted[:, :, None] - levels).argmin(2)
    result = xp.stack((periods[r, pitches], volumes), axis=2)
    return (result if xp is np else result.get()), divisors


def fit_synth(audio, xp=np, *, hz, pit=False):
    """Return 22 AY bytes and, optionally, two little-endian PIT divisors."""
    if hz not in SYNTH_RATES or not len(audio):
        raise ValueError("Expected nonempty audio and a supported synth rate")
    hop = RATE // hz
    padded = np.pad(audio, (2048-hop//2, 2048+hop))
    rms = np.sqrt(np.mean(np.pad(audio, (0, -len(audio) % hop)).reshape(-1, hop)**2, axis=1))
    gain = min(8.0, (1.95 if pit else 1.25) / max(np.percentile(rms, 95), 1e-8))
    frames = np.zeros((len(rms), 26 if pit else 22), np.uint8)
    frames[:, [7, 18]] = 63
    if pit:
        # Smooth the timer envelope over roughly 30 ms to limit rapid gating.
        radius = max(1, round(0.015*hz))
        window = np.ones(2*radius+1) / (2*radius+1)
        smooth = np.convolve(np.pad(rms, radius, mode="edge"), window, mode="valid")
    atoms = dictionary(xp)
    analysis = spectra(padded, hop, len(rms), xp)
    last = np.zeros(6)
    timers = np.zeros(2) if pit else None
    for start in range(0, len(rms), 256):
        block, attacks = map(np.stack, zip(*islice(analysis, 256)))
        mid = np.median(attacks[:, 160:480], axis=1)
        high = np.median(attacks[:, 480:], axis=1)
        energy = rms[start:start+len(block)]
        hiss = np.minimum(0.6*energy, 6*mid + 10*high)
        target = gain*np.sqrt(energy**2-hiss**2)
        timer_level = None
        if pit:
            timer_level = np.minimum(gain*smooth[start:start+len(block)], 1.5*target)
        fitted, divisors = fit_batch(xp, atoms, block, target, timers, timer_level, hiss > 0.008)
        if divisors is not None:
            frames[start:start+len(block), 22:] = divisors.astype("<u2").view(np.uint8)
        for j, choices in enumerate(fitted):
            frame = frames[start+j]
            voices = sorted(((AY_CLOCK/(16*int(p)), int(v)) for p, v in choices if v),
                            key=lambda voice: -voice[1])
            free = set(range(6))
            if hiss[j] > 0.008:
                free.remove(5)
                frame[17] = 12 if high[j] > mid[j] else 18 if high[j] > mid[j]*0.4 else 22
                frame[18] = 31
                frame[21] = np.abs(LEVEL-min(1, gain*hiss[j])*10000).argmin()
                last[5] = 0
            for ch, freq, vol in assign(voices, last, free):
                last[ch] = freq
                chip, slot = divmod(ch, 3)
                offset = 11*chip
                period = round(AY_CLOCK/(16*freq))
                frame[offset+2*slot:offset+2*slot+2] = period & 255, period >> 8
                frame[offset+7] -= 1 << slot
                frame[offset+8+slot] = vol
            for ch in free:
                last[ch] = 0
    return frames
