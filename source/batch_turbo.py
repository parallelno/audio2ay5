"""Convert songs to native dual-AY Turbo Sound and full-length MP3 previews."""

import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType

import numpy as np

from audio2ay import decode, output
from chips import load, render, save
from encode import backend, synth
from turbosound import song_parts


ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ("long_suno", "long_real", "long_chiptunes")
EXTENSIONS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma"}


def convert(src: Path, dest: Path, xp: ModuleType) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp)
        ym = work / "song.ym"
        save(ym, "dual", 50, synth(decode(src), "dual", xp))
        hz, streams = load(ym, "dual")
        parts = song_parts(streams, src.stem)
        names = []
        for i, data in enumerate(parts, 1):
            suffix = "" if len(parts) == 1 else f".part{i:02d}"
            name = f"{src.stem}{suffix}.ts"
            (work / name).write_bytes(data)
            names.append(name)
        if len(parts) > 1:
            (work / f"{src.stem}.m3u").write_text("\n".join(names) + "\n", encoding="utf-8")
        output(render(hz, streams), work / f"{src.stem}.mp3")
        for path in work.iterdir():
            if path.suffix != ".ym":
                path.replace(dest / path.name)
    return len(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="*", type=Path, help="audio files or folders")
    parser.add_argument("--device", choices=("auto", "cpu", "gpu"), default="auto")
    args = parser.parse_args()
    jobs = {}
    for item in args.inputs or [ROOT / "samples" / name for name in FOLDERS]:
        if not item.exists():
            parser.error(f"not found: {item}")
        files = [item]
        if item.is_dir():
            files = sorted(p for p in item.iterdir()
                           if p.is_file() and p.suffix.lower() in EXTENSIONS)
        if not files:
            parser.error(f"no supported audio files in {item}")
        for src in files:
            src = src.resolve()
            dest = ROOT / "results" / "turbo" / src.parent.name / f"{src.stem}.mp3"
            if dest.resolve() == src or (dest in jobs and jobs[dest] != src):
                parser.error(f"conflicting output: {dest}")
            jobs[dest] = src
    xp = backend(args.device)
    print("Device:", "CPU" if xp is np else xp.cuda.runtime.getDeviceProperties(0)["name"].decode())
    failures = 0
    for i, (dest, src) in enumerate(jobs.items(), 1):
        print(f"[{i}/{len(jobs)}] {src.name} -> {dest.parent}")
        try:
            count = convert(src, dest.parent, xp)
            print(f"  {count} TS file(s) + {dest.name}")
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
            print(f"{src}: {exc}", file=sys.stderr)
            failures += 1
    print(f"{len(jobs)-failures} converted, {failures} failed")
    return int(failures != 0)


if __name__ == "__main__":
    sys.exit(main())
