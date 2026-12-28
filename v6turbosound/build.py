"""Build a bootable Vector-06C disk from 50 Hz audio2ay5 TurboSound files."""
import argparse
from pathlib import Path
import struct
import subprocess
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "source"))
from turbosound import unpack_pt3
from v6turbosound100hz.packed import FRAME, build_disk

BUILD = HERE / "build"
DEFAULT = [ROOT / "results" / group / "01_synth_dual.ts"
           for group in ("long_chiptunes", "long_real")]
SAMPLER = [ROOT / "results" / "turbo" / "long_chiptunes" / name for name in
           ("00.ts", "01.ts", "02.ts", "03.ts", "04.part01.ts")]
SAMPLER += [ROOT / "results" / "turbo" / "long_suno" / name for name in
            ("8-BitNostalgia.part01.ts", "Dungeon_Ore.part01.ts", "Goblins_Lair.ts",
             "Pixel_Hearthbeat.part01.ts", "The_Last_Pixel.ts")]
HZ = 50
CLIP_FRAMES = 11 * HZ
MAX_TRACKS = 17


def collection():
    playlist = ROOT / "fdd_tracks.txt"
    entries = []
    missing = []
    for number, line in enumerate(playlist.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        path = ROOT / line
        if path.suffix.lower() in (".ts", ".m3u"):
            candidates = (path,)
        else:
            export = ROOT / "results" / "turbo" / path.parent.name / path.name
            candidates = (export.with_suffix(".m3u"), export.with_suffix(".ts"))
            if not any(p.is_file() for p in candidates):
                if not path.is_file():
                    raise FileNotFoundError(f"{playlist.name}:{number}: missing audio or export: {line}")
                missing.append(path)
        entries.append((number, line, candidates))
    if not 1 <= len(entries) <= MAX_TRACKS:
        raise ValueError(f"{playlist.name}: select 1 to {MAX_TRACKS} tracks, got {len(entries)}")
    if missing:
        subprocess.run([sys.executable, "-u", ROOT / "source" / "batch_turbo.py", *missing],
                       check=True)
    tracks = []
    for number, line, candidates in entries:
        path = next((p for p in candidates if p.is_file()), None)
        if path is None:
            raise FileNotFoundError(f"{playlist.name}:{number}: missing TurboSound export: {line}")
        tracks.append(path)
    return tracks


def read_tracks(paths, sampler=False):
    tracks = []
    for path in paths:
        parts = [path]
        if path.suffix.lower() == ".m3u":
            parts = [path.parent / line for line in path.read_text(encoding="utf-8-sig").splitlines()
                     if line and not line.startswith("#")]
        song = b"".join(map(decode, parts))
        if not song:
            raise ValueError(f"Empty playlist: {path}")
        name = path.stem.split(".part")[0]
        if path.parent.name in ("long_chiptunes", "long_real"):
            name = path.parent.name[5:] + " " + name.split("_")[0]
        tracks.append((name, song[:CLIP_FRAMES*FRAME] if sampler else song))
    return tracks


def decode(path):
    data = path.read_bytes()
    a, n, b, m, tag = struct.unpack("<4sH4sH4s", data[-16:])
    if (a, b, tag, n + m) != (b"PT3!", b"PT3!", b"02TS", len(data) - 16):
        raise ValueError(f"{path}: invalid TurboSound footer")
    chips = []
    for part in (data[:n], data[n:-16]):
        if len(part) < 202 or part[100] != 1 or not part[101]:
            raise ValueError(f"{path}: expected audio2ay5 50 Hz PT3")
        chips.append(unpack_pt3(part))
    if not len(chips[0]) or chips[0].shape != chips[1].shape:
        raise ValueError(f"{path}: expected two equal nonempty streams")
    return np.hstack(chips).astype(np.uint8).tobytes()


def build(paths, sampler=False):
    if not 1 <= len(paths) <= MAX_TRACKS:
        raise ValueError(f"Select 1 to {MAX_TRACKS} tracks")
    build_disk(read_tracks(paths, sampler), BUILD, HZ)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sampler", action="store_true", help="ten 11-second excerpts")
    mode.add_argument("--collection", action="store_true", help="use fdd_tracks.txt")
    parser.add_argument("tracks", nargs="*", type=Path)
    args = parser.parse_args()
    if (args.sampler or args.collection) and args.tracks:
        parser.error("--sampler and --collection use their own playlists")
    paths = collection() if args.collection else SAMPLER if args.sampler else args.tracks or DEFAULT
    build(paths, args.sampler)
