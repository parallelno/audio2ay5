"""Exercise both profiles with audio2ay3's short fixtures and compare real mixes."""

from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from audio2ay import decode, output
from chips import AY_CLOCK, MODES, PIT_CLOCK, PROFILES, RATE, load, render, render_synth, save
from encode import dac, synth
from fit_synth import fit_synth
from turbosound import export_ts, song_parts, unpack_pt3

V3 = Path(__file__).resolve().parents[2] / "audio2ay3"


def snr(x, y):
    y = y[:len(x)]
    error = x - y * (x @ y) / (y @ y)
    return 20 * np.log10(np.linalg.norm(x) / np.linalg.norm(error))


def similarity(x, y):
    """Cosine of time-aligned, square-root magnitude spectra."""
    n = min(len(x), len(y)) // 2048

    def features(audio):
        blocks = audio[:n*2048].reshape(n, 2048)
        return np.sqrt(np.abs(np.fft.rfft(blocks * np.hanning(2048)))).ravel()

    a, b = features(x), features(y)
    return (a @ b) / (np.linalg.norm(a) * np.linalg.norm(b))


class AudioTests(unittest.TestCase):
    def test_fit_tone_and_silence(self):
        t = np.arange(RATE // 2) / RATE
        audio = np.where(t < 0.25, np.sin(2*np.pi*220*t), 0)
        frames = fit_synth(audio, hz=100, pit=True)
        np.testing.assert_array_equal(fit_synth(audio, hz=100)[5:20, 7], 62)
        timers = frames[:, 22:].copy().view("<u2")
        np.testing.assert_allclose(PIT_CLOCK/timers[5:20, 0], 220, atol=1)
        np.testing.assert_array_equal(timers[:, 1], 2)
        np.testing.assert_array_equal(timers[25:], 2)
        np.testing.assert_array_equal(frames[5:20, [7, 18]], 63)
        np.testing.assert_array_equal(frames[25:, [7, 18]], 63)
        np.testing.assert_array_equal(frames[25:, [8, 9, 10, 19, 20, 21]], 0)

    def test_fit_sustained_timer_duet(self):
        t = np.arange(2*RATE) / RATE
        audio = 0.3*(np.sin(2*np.pi*110*t) + np.sin(2*np.pi*440*t))
        for hz in (50, 100, 200):
            with self.subTest(hz=hz):
                frames = fit_synth(audio, hz=hz, pit=True)
                divisors = frames[10:-10, 22:].copy().view("<u2")
                np.testing.assert_allclose(PIT_CLOCK/divisors[:, 0], 110, atol=1)
                np.testing.assert_allclose(PIT_CLOCK/divisors[:, 1], 440, atol=2)
                np.testing.assert_array_equal(frames[10:-10, [7, 18]], 63)

    def test_fit_timer_chord(self):
        t = np.arange(2*RATE) / RATE
        chord = [220, 363, 449, 581, 623, 773, 988, 1080]
        audio = sum((0.30 if i < 2 else 0.06)*np.sin(2*np.pi*f*t)
                    for i, f in enumerate(chord))
        audio[:-4000] *= 0.22
        frames = fit_synth(audio, hz=200, pit=True)
        divisors = frames[:, 22:].copy().view("<u2")
        both = divisors[(divisors != 2).all(axis=1)]
        self.assertGreater(len(both), 0)
        np.testing.assert_allclose(PIT_CLOCK/both[0], chord[:2], rtol=0.02)

    def test_timer_mix(self):
        ay = np.zeros((100, 16), np.uint8)
        timers = np.tile(np.array([3000, 6000], np.uint16), (100, 1))
        for pit, expected in [(timers[:, 0], [500]), (timers, [250, 500])]:
            pcm = render(100, [ay, ay, pit])
            spectrum = np.abs(np.fft.rfft(pcm))
            peaks = np.argsort(spectrum)[-len(expected):]
            np.testing.assert_array_equal(np.sort(peaks), expected)
        timers.fill(2)
        np.testing.assert_array_equal(render(100, [ay, ay, timers]), 0)

    def test_long_turbo_sound(self):
        regs = np.zeros((5441, 16), np.uint8)
        regs[:, 0] = np.arange(len(regs)) % 256
        regs[:, 7] = 62
        regs[:, 8] = 12
        streams = [regs, regs[::-1]]
        parts = song_parts(streams, "long")
        self.assertEqual(len(parts), 2)
        decoded = [[], []]
        for data in parts:
            _, n, _, m, _ = struct.unpack("<4sH4sH4s", data[-16:])
            self.assertEqual(n+m, len(data)-16)
            decoded[0].append(unpack_pt3(data[:n]))
            decoded[1].append(unpack_pt3(data[n:-16]))
        for result, original in zip(decoded, streams):
            np.testing.assert_array_equal(np.concatenate(result), original[:, :11])

    def test_turbo_sound(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "song.ym"
            dest = path.with_suffix(".ts")
            audio = decode(V3 / "samples" / "short" / "03_drum_loop.wav")
            save(path, "dual", 50, synth(audio, "dual"))
            export_ts(path, dest)
            data = dest.read_bytes()
            a, n, b, m, tag = struct.unpack("<4sH4sH4s", data[-16:])
            self.assertEqual((a, b, tag, n+m), (b"PT3!", b"PT3!", b"02TS", len(data)-16))
            for part, regs in zip((data[:n], data[n:-16]), load(path, "dual")[1]):
                np.testing.assert_array_equal(unpack_pt3(part), regs[:, :11])
            save(path, "dual", RATE, dac(audio, "dual"))
            with self.assertRaisesRegex(ValueError, "50 Hz"):
                export_ts(path, dest)

    def test_synth_mix_and_register_steps(self):
        frames = np.zeros((3, 22), dtype=np.uint16)
        frames[:, 7] = 63
        frames[1, 8] = 15
        frames[:, 11] = 250
        frames[:, 18] = 62
        frames[:, 19] = 12
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "pair.ym"
            save(path, "dual", 50, frames)
            _, pair = load(path, "dual")
            first = render_synth(load(path, "ay")[1])
            second = render_synth(load(path.with_suffix(".ay2.ym"), "ay")[1])
            # Mixer disabled: a volume step must survive, not be centered per frame.
            self.assertAlmostEqual(first[1500], 1 / 3, places=6)
            self.assertEqual(first[500], 0)
            self.assertGreater(np.std(second), 0.05)
            np.testing.assert_allclose(render_synth(pair), first + second, atol=1e-6)

    def test_square_wave_partial_uses_one_voice(self):
        t = np.arange(RATE // 5) / RATE
        audio = np.sin(2*np.pi*220*t) + np.sin(2*np.pi*660*t)/3
        steady = synth(audio, "dual")[3:-3]
        np.testing.assert_array_equal(steady[:, 7], 62)
        np.testing.assert_array_equal(steady[:, 18], 63)
        periods = steady[:, 0] + 256*steady[:, 1]
        np.testing.assert_allclose(AY_CLOCK / (16*periods), 220, atol=1)

    def test_louder_note_does_not_steal_held_voice(self):
        t = np.arange(RATE // 2) / RATE
        audio = 0.1*np.sin(2*np.pi*440*t) + (t >= 0.25)*0.4*np.sin(2*np.pi*390*t)
        frames = synth(audio, "dual")
        periods = frames[:, 0] + 256*frames[:, 1]
        np.testing.assert_allclose(AY_CLOCK / (16*periods[[6, 20]]), 440, atol=6)
        self.assertGreater(frames[20, 9], frames[20, 8])

    def test_noise_burst_does_not_leak_into_silence(self):
        audio = np.zeros(9000)
        audio[3000:6000] = np.random.default_rng(42).normal(0, 0.2, 3000)
        frames = synth(audio, "dual")
        np.testing.assert_array_equal(frames[3:6, 18] & 32, 0)
        self.assertTrue(np.all(frames[3:6, 21] > 0))
        np.testing.assert_array_equal(frames[[2, 6], 7], 63)
        np.testing.assert_array_equal(frames[[2, 6], 18], 63)

    def test_high_rate_synth(self):
        t = np.arange(RATE // 5) / RATE
        for hz in (100, 200, 250, 400):
            with self.subTest(hz=hz):
                pulse = (np.arange(len(t))//(RATE//hz)) % 2
                audio = np.sin(2*np.pi*440*t) * np.where(pulse, 0.2, 0)
                frames = synth(audio, "dual", hz=hz)
                self.assertEqual(frames.shape, (hz//5, 22))
                self.assertFalse(np.array_equal(frames[::2], frames[1::2]))
                streams = [np.pad(chip.astype(np.uint8), ((0, 0), (0, 5)))
                           for chip in np.split(frames, 2, axis=1)]
                pcm = render(hz, streams)
                self.assertEqual(len(pcm), len(audio))
                self.assertGreater(np.std(pcm), 0.01)

    def test_short_tracks(self):
        tracks = sorted((V3 / "samples" / "short").glob("*"))
        self.assertTrue(tracks)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "song.ym"
            for src in tracks:
                for mode, threshold in zip(MODES, (30, 60, 75)):
                    with self.subTest(track=src.name, mode=mode):
                        for hz in PROFILES.values():
                            sample_rate = RATE if hz == 50 else hz
                            x = decode(src, rate=sample_rate)
                            frames = synth(x, mode) if hz == 50 else dac(x, mode, hz)
                            save(path, mode, hz, frames)
                            rate, streams = load(path, mode)
                            self.assertEqual(rate, hz)
                            y = render(rate, streams)
                            self.assertTrue(len(x) <= len(y) < len(x) + RATE//hz)
                            self.assertGreater(np.std(y), 0.01)
                            if hz != 50:
                                score = snr(x, y)
                                print(src.name, mode, hz, f"{score:.1f} dB")
                                self.assertGreater(score, threshold)
                            else:
                                self.assertGreater(similarity(x, y), 0.2)
                            mp3 = path.with_suffix(".mp3")
                            output(y, mp3, sample_rate)
                            preview = decode(mp3, rate=sample_rate)
                            self.assertLess(abs(len(preview)-len(y)), 4)
                            self.assertGreater(similarity(y, preview), 0.9)

    def test_silence_and_invalid_timer(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "quiet.ym"
            for hz, codec in ((RATE, dac), (50, synth)):
                save(path, "dual-pit", hz, codec(np.zeros(2123), "dual-pit"))
                self.assertFalse(render(*load(path, "dual-pit")).any())
                pit = path.with_suffix(".pit")
                pit.write_bytes(pit.read_bytes()[:-1])
                with self.assertRaisesRegex(ValueError, "timer"):
                    load(path, "dual-pit")

    def test_reference_mixes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "mix.ym"
            for folder in ("long_real", "long_chiptunes"):
                x = decode(V3 / "samples" / folder / "00.m4a", 12)
                old = decode(V3 / "results" / "demucs-ft_dual" / folder / "00.mp3", 12)
                baseline = similarity(x, old)
                print(folder, f"v3 dual MP3: {baseline:.4f}")
                for hz, codec in ((50, synth), (RATE, dac)):
                    save(path, "dual", hz, codec(x, "dual"))
                    y = render(*load(path, "dual"))
                    mp3 = path.with_suffix(".mp3")
                    output(y, mp3)
                    score = similarity(x, decode(mp3))
                    print(folder, hz, f"v4 dual MP3: {score:.4f}")
                    self.assertGreater(score, baseline)


if __name__ == "__main__":
    unittest.main()
