"""Build the 100 Hz TurboSound floppy from original audio, not 50 Hz exports."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "source"))
from v6turbosound100hz.packed import build_disk, cached
from audio2ay import decode
from encode import backend, synth

BUILD = Path(__file__).resolve().parent / "build"
HZ = 100
PLAYLIST = ROOT / "fdd_tracks100hz.txt"


def read_tracks(paths):
    sources = [Path(__file__), *(ROOT / "source" / f"{name}.py"
                                for name in ("audio2ay", "encode", "chips"))]
    dependencies = [sha256(source.read_bytes()).digest() for source in sources]
    dependencies.append(sha256(subprocess.check_output(["ffmpeg", "-version"])).digest())
    xp = None

    def convert():
        nonlocal xp
        start = perf_counter()
        audio = decode(path)
        print(f"    Decode: {perf_counter()-start:.2f}s", flush=True)
        start = perf_counter()
        if xp is None:
            xp = backend("auto")
        print(f"    Synthesis: {xp.__name__} FFT", flush=True)
        raw = synth(audio, "dual", xp, hz=HZ).astype("uint8").tobytes()
        print(f"    Synthesis: {perf_counter()-start:.2f}s", flush=True)
        return [raw]

    for i, path in enumerate(paths, 1):
        print(f"[{i}/{len(paths)}] 100 Hz: {path.name}", flush=True)
        name = path.stem
        if path.parent.name in ("long_chiptunes", "long_real"):
            name = path.parent.name[5:] + " " + name
        raw, = cached(BUILD, "audio", path.read_bytes(), dependencies, convert)
        yield name, raw


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tracks", nargs="*", type=Path)
    args = parser.parse_args()
    paths = args.tracks or [ROOT / line.strip() for line in PLAYLIST.read_text(
        encoding="utf-8-sig").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    build_disk(read_tracks(paths), BUILD, HZ)
