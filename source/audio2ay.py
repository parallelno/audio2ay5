"""Convert audio, render register files, or listen via FFplay."""

import argparse
from pathlib import Path
import subprocess

import numpy as np

from chips import MODES, PROFILES, RATE, load, paths, render, save
from encode import backend, dac, synth
from turbosound import export_ts


def decode(path: Path, seconds: float | None = None, rate: int = RATE) -> np.ndarray:
    limit = ["-t", str(seconds)] if seconds is not None else []
    result = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path),
                             *limit, "-vn", "-ac", "1", "-ar", str(rate),
                             "-f", "f32le", "-"], check=True, stdout=subprocess.PIPE)
    audio = np.frombuffer(result.stdout, "<f4")
    if not len(audio) or not np.isfinite(audio).all():
        raise ValueError("empty or non-finite audio")
    audio = audio.astype(float)
    audio -= audio.mean()
    return audio / max(np.abs(audio).max(), 1e-10)


def output(audio: np.ndarray, dest: Path | None, rate: int = RATE) -> None:
    raw = ["-f", "f32le", "-ar", str(rate), "-ac", "1"]
    if dest is None:
        command = ["ffplay", "-nodisp", "-autoexit", "-v", "error",
                   "-f", "f32le", "-ar", str(rate), "-ch_layout", "mono", "-i", "-"]
    else:
        suffix = dest.suffix.lower()
        if suffix not in (".mp3", ".wav"):
            raise ValueError("preview output must be .mp3 or .wav")
        codec = ["-ar", "48000", "-c:a", "libmp3lame", "-q:a", "0"] if suffix == ".mp3" else ["-c:a", "pcm_s24le"]
        command = ["ffmpeg", "-v", "error", "-y", *raw, "-i", "-", *codec, str(dest)]
    subprocess.run(command, input=audio.astype("<f4").tobytes(), check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    ts = commands.add_parser("turbo", help="package two 50 Hz AY streams for Ay_Emul (no PIT)")
    ts.add_argument("input", type=Path)
    ts.add_argument("output", type=Path)
    for action in ("convert", "render", "play"):
        sub = commands.add_parser(action)
        sub.add_argument("input", type=Path)
        if action != "play":
            sub.add_argument("output", type=Path)
        sub.add_argument("--mode", choices=MODES, default="ay")
        if action == "convert":
            sub.add_argument("--profile", choices=PROFILES, default="dac")
            sub.add_argument("--device", choices=("auto", "cpu", "gpu"), default="auto",
                             help="prefer CUDA when installed (default: auto)")
            sub.add_argument("--seconds", type=float)
    args = parser.parse_args()
    try:
        if args.action == "turbo":
            export_ts(args.input, args.output)
            print("Turbo Sound (two AYs only, no PIT):", args.output)
        elif args.action == "convert":
            if args.seconds is not None and not (0 < args.seconds < float("inf")):
                parser.error("--seconds must be positive and finite")
            files = paths(args.output, args.mode)
            if args.input.resolve() in [file.resolve() for file in files]:
                parser.error("output would overwrite input")
            hz = PROFILES[args.profile]
            audio = decode(args.input, args.seconds, RATE if hz == 50 else hz)
            xp = backend(args.device)
            print("Device:", "CPU" if xp is np else xp.cuda.runtime.getDeviceProperties(0)["name"].decode())
            frames = synth(audio, args.mode, xp) if hz == 50 else dac(audio, args.mode, hz, xp)
            save(args.output, args.mode, hz, frames)
            print(f"{len(frames)} frames at {hz} Hz:", *files)
        else:
            hz, streams = load(args.input, args.mode)
            print("Playing register streams:" if args.action == "play" else "Rendering register streams:",
                  *paths(args.input, args.mode))
            output(render(hz, streams), args.output if args.action == "render" else None,
                   RATE if hz == 50 else hz)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
