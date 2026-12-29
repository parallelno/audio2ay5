"""Build a bootable Vector-06C TurboSound disk at one selected rate."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import sys
from time import perf_counter

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "source"))
from audio2ay import decode as decode_audio
from chips import SYNTH_RATES
from encode import backend, synth
from fit_synth import fit_synth
from turbosound import unpack_pt3
from v6turbosound.packed import FRAME, build_disk, cached

BUILD = HERE / "build"
DEFAULT = [ROOT / "results" / group / "01_synth_dual.ts"
           for group in ("long_chiptunes", "long_real")]
SAMPLER = [ROOT / "results" / "turbo" / "long_chiptunes" / name for name in
           ("00.ts", "01.ts", "02.ts", "03.ts", "04.part01.ts")]
SAMPLER += [ROOT / "results" / "turbo" / "long_suno" / name for name in
            ("8-BitNostalgia.part01.ts", "Dungeon_Ore.part01.ts", "Goblins_Lair.ts",
             "Pixel_Hearthbeat.part01.ts", "The_Last_Pixel.ts")]
EXPORTS = (".ts", ".m3u")
MAX_TRACKS = 17


def collection(hz):
    playlist = ROOT / "fdd_tracks.txt"
    entries = []
    for number, line in enumerate(playlist.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        path = ROOT / line
        if hz == 50 and not path.is_file() and path.suffix.lower() not in EXPORTS:
            export = ROOT / "results" / "turbo" / path.parent.name / path.name
            path = next((p for p in (export.with_suffix(".m3u"), export.with_suffix(".ts"))
                         if p.is_file()), path)
        if not path.is_file():
            raise FileNotFoundError(f"{playlist.name}:{number}: missing track: {line}")
        entries.append(path)
    return entries


def read_tracks(paths, hz, sampler=False, encoder="classic"):
    dependencies = []
    xp = None

    def convert(path):
        nonlocal xp
        start = perf_counter()
        audio = decode_audio(path)
        print(f"    Decode: {perf_counter()-start:.2f}s", flush=True)
        start = perf_counter()
        if xp is None:
            xp = backend("auto")
        print(f"    Synthesis: {xp.__name__} FFT", flush=True)
        if encoder == "classic":
            raw = synth(audio, "dual", xp, hz=hz).astype("uint8").tobytes()
        else:
            raw = fit_synth(audio, xp, hz=hz, pit=encoder == "fit-pit").tobytes()
        print(f"    Synthesis: {perf_counter()-start:.2f}s", flush=True)
        return [raw]

    for i, path in enumerate(paths, 1):
        print(f"[{i}/{len(paths)}] {hz} Hz: {path.name}", flush=True)
        if path.suffix.lower() in EXPORTS:
            parts = [path]
            if path.suffix.lower() == ".m3u":
                parts = [path.parent / line for line in path.read_text(encoding="utf-8-sig").splitlines()
                         if line and not line.startswith("#")]
            song = b"".join(map(decode, parts))
            if not song:
                raise ValueError(f"Empty playlist: {path}")
        else:
            if not dependencies:
                sources = [Path(__file__), *(ROOT / "source" / f"{name}.py"
                                             for name in ("audio2ay", "encode", "chips"))]
                if encoder != "classic":
                    sources.append(ROOT / "source" / "fit_synth.py")
                dependencies = [sha256(source.read_bytes()).digest() for source in sources]
                dependencies.append(sha256(subprocess.check_output(["ffmpeg", "-version"])).digest())
            song, = cached(BUILD, f"audio-{encoder}-{hz}hz", path.read_bytes(), dependencies,
                           lambda path=path: convert(path))
        name = path.stem.split(".part")[0]
        if path.parent.name in ("long_chiptunes", "long_real"):
            name = path.parent.name[5:] + " " + name.split("_")[0]
        yield name, song[:11*hz*FRAME] if sampler else song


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


def arguments(description, *, testing=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--hz", type=int, choices=SYNTH_RATES, default=50)
    parser.add_argument("--synth", choices=("classic", "fit", "fit-pit"), default="classic")
    parser.add_argument("--static", action="store_true", help="disable meter and wave animation")
    if testing:
        parser.add_argument("--video", action="store_true", help="record ten seconds per track")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sampler", action="store_true", help="ten 11-second excerpts")
    mode.add_argument("--collection", action="store_true", help="use fdd_tracks.txt")
    parser.add_argument("tracks", nargs="*", type=Path)
    args = parser.parse_args()
    if args.hz > 200 and not args.static:
        parser.error("rates above 200 Hz require --static")
    if args.synth == "fit-pit" and args.hz > 200:
        parser.error("fit-pit supports 50, 100 and 200 Hz")
    if (args.sampler or args.collection) and args.tracks:
        parser.error("--sampler and --collection use their own playlists")
    if args.sampler:
        paths = SAMPLER
    elif args.collection or ((args.hz != 50 or args.synth != "classic") and not args.tracks):
        paths = collection(args.hz)
    else:
        paths = args.tracks or DEFAULT
    if not 1 <= len(paths) <= MAX_TRACKS:
        parser.error(f"Select 1 to {MAX_TRACKS} tracks")
    if (args.hz != 50 or args.synth != "classic") and any(path.suffix.lower() in EXPORTS for path in paths):
        parser.error("TS/M3U exports and --sampler require classic 50 Hz; use original audio")
    suffix = "-static" if args.static else ""
    if args.synth != "classic":
        suffix += "-" + args.synth
    return args, paths, BUILD / f"{args.hz}hz{suffix}"


if __name__ == "__main__":
    args, paths, output = arguments(__doc__)
    build_disk(read_tracks(paths, args.hz, args.sampler, args.synth), output, args.hz,
               static=args.static, pit=args.synth == "fit-pit")
