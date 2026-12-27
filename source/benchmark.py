"""Full-song CPU vs CUDA benchmark. Run with the GPU requirements installed."""

import csv
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from audio2ay import decode, output
from chips import MODES, PROFILES, RATE, load, render, save
from encode import backend, dac, synth
from test_audio import similarity

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def cli_seconds(src, profile, device):
    with TemporaryDirectory(dir=RESULTS) as tmp:
        command = [sys.executable, str(ROOT / "source" / "audio2ay.py"),
                   "convert", str(src), str(Path(tmp) / "01.ym"), "--mode", "dual-pit",
                   "--profile", profile, "--device", device]
        start = perf_counter()
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        return perf_counter() - start


def measure(audio, mode, hz, xp):
    timings = []
    for _ in range(3):
        start = perf_counter()
        frames = synth(audio, mode, xp) if hz == 50 else dac(audio, mode, hz, xp)
        timings.append(perf_counter() - start)
    return frames, median(timings)


def main():
    gpu = backend("gpu")
    print(gpu.cuda.runtime.getDeviceProperties(0)["name"].decode())
    RESULTS.mkdir(exist_ok=True)
    for hz in PROFILES.values():
        measure(np.zeros(4096), "dual-pit", hz, gpu)
    with (RESULTS / "benchmark.csv").open("w", newline="") as f:
        table = csv.writer(f)
        table.writerow(["track", "profile", "mode", "seconds", "frames", "cpu_encode_s",
                        "gpu_encode_s", "encode_speedup", "cpu_cli_s", "gpu_cli_s",
                        "different_registers", "mp3_similarity", "v3_dual_similarity"])
        for folder in ("long_real", "long_chiptunes"):
            src = ROOT / "samples" / folder / "01.m4a"
            original = decode(src)
            reference = ROOT.parent / "audio2ay3" / "results" / "demucs-ft_dual" / folder / "01.mp3"
            baseline = similarity(original, decode(reference))
            for profile, hz in PROFILES.items():
                rate = RATE if hz == 50 else hz
                audio = original if rate == RATE else decode(src, rate=rate)
                for mode in MODES:
                    path = RESULTS / folder / f"01_{profile}_{mode}.ym"
                    cpu, tc = measure(audio, mode, hz, np)
                    frames, tg = measure(audio, mode, hz, gpu)
                    differences = np.count_nonzero(cpu != frames)
                    save(path, mode, hz, frames)
                    loaded_hz, streams = load(path, mode)
                    y = render(loaded_hz, streams)
                    if hz == 50 and mode != "ay":
                        for i, regs in enumerate(streams[:2], 1):
                            output(render(hz, [regs]), path.with_suffix(f".ay{i}.mp3"))
                    mp3 = path.with_suffix(".mp3")
                    output(y, mp3, rate)
                    preview = decode(mp3)
                    if abs(len(preview) - len(original)) > RATE // 50 + 5:
                        raise ValueError(f"preview duration mismatch: {mp3}")
                    score = similarity(original, preview)
                    cold = ["", ""]
                    if mode == "dual-pit":
                        cold = [f"{cli_seconds(src, profile, device):.4f}" for device in ("cpu", "gpu")]
                    row = [folder, profile, mode, len(frames)/hz, len(frames), f"{tc:.4f}",
                           f"{tg:.4f}", f"{tc/tg:.2f}", *cold, differences,
                           f"{score:.5f}", f"{baseline:.5f}"]
                    table.writerow(row)
                    f.flush()
                    print(*row)
                    if differences:
                        raise ValueError(f"CPU/GPU register mismatch: {path}")


if __name__ == "__main__":
    main()
