"""Build the 100 Hz TurboSound floppy from original audio, not 50 Hz exports."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "source"))
from v6turbosound100hz.packed import build_disk
from audio2ay import decode
from encode import synth

BUILD = Path(__file__).resolve().parent / "build"
HZ = 100
PLAYLIST = ROOT / "fdd_tracks100hz.txt"


def read_tracks(paths):
    for path in paths:
        print(f"100 Hz: {path.name}", flush=True)
        name = path.stem
        if path.parent.name in ("long_chiptunes", "long_real"):
            name = path.parent.name[5:] + " " + name
        yield name, synth(decode(path), "dual", hz=HZ).astype("uint8").tobytes()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tracks", nargs="*", type=Path)
    args = parser.parse_args()
    paths = args.tracks or [ROOT / line.strip() for line in PLAYLIST.read_text(
        encoding="utf-8-sig").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    build_disk(read_tracks(paths), BUILD, HZ)
