"""Exercise both profiles with audio2ay3's short fixtures and compare real mixes."""

from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from audio2ay import decode, output
from chips import MODES, PROFILES, RATE, load, render, render_synth, save
from encode import dac, synth
from turbosound import export_ts, song_parts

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


def unpack_pt3(data):
    """Read the PT3 commands used by the exporter back into R0-R10."""
    def word(pos):
        return struct.unpack_from("<H", data, pos)[0]

    patterns = []
    for position in data[201:201+data[101]]:
        channels = []
        for ch in range(3):
            ptr = word(word(103) + 2*(position + ch))
            rows = []
            volume, sample, noise = 15, 1, 0
            while data[ptr]:
                op = data[ptr]
                ptr += 1
                if op == 0xb1 and data[ptr] == 1:
                    ptr += 1
                elif 0x20 <= op <= 0x3f:
                    noise = op & 31
                elif 0xd1 <= op <= 0xef:
                    sample = op - 0xd0
                elif 0xc1 <= op <= 0xcf:
                    volume = op & 15
                elif op == 3 and data[ptr] == 0x50:
                    base = word(105 + 2*sample)
                    line = data[ptr+1]
                    if line >= data[base+1]:
                        raise ValueError("invalid PT3 sample position")
                    ptr += 2
                    offset = base + 2 + 4*line
                    period = (0xc22 + word(offset+2)) & 4095
                    flags = data[offset+1]
                    rows.append((period, noise, ((flags >> 4) & 9) << ch,
                                 volume if flags & 15 else 0))
                else:
                    raise ValueError(f"unexpected PT3 opcode {op}")
            channels.append(rows)
        for row in zip(*channels, strict=True):
            periods = [b for p, *_ in row for b in (p & 255, p >> 8)]
            patterns.append([*periods, row[0][1], sum(v[2] for v in row), *(v[3] for v in row)])
    return np.array(patterns)


class AudioTests(unittest.TestCase):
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
