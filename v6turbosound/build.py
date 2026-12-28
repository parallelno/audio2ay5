"""Build a bootable Vector-06C disk from audio2ay5 TurboSound files."""
import argparse
import csv
import os
from math import ceil, sin, tau
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np

from scenery import label, screen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = ROOT.parent
sys.path.insert(0, str(ROOT / "source"))
from turbosound import unpack_pt3

BUILD = HERE / "build"
DEFAULT = [ROOT / "results" / group / "01_synth_dual.ts"
           for group in ("long_chiptunes", "long_real")]
SAMPLER = [ROOT / "results" / "turbo" / "long_chiptunes" / name for name in
           ("00.ts", "01.ts", "02.ts", "03.ts", "04.part01.ts")]
SAMPLER += [ROOT / "results" / "turbo" / "long_suno" / name for name in
            ("8-BitNostalgia.part01.ts", "Dungeon_Ore.part01.ts", "Goblins_Lair.ts",
             "Pixel_Hearthbeat.part01.ts", "The_Last_Pixel.ts")]
CLIP_FRAMES = 550
FRAME = 22
BLOCK = 256
PACKED = 0x5000
DECODED = 0x6400
BLOCKS_PER_BANK = 65536 // (FRAME * BLOCK)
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


def pack(zx0, folder, data):
    # One page per register; padding is never played.
    raw = folder / "pages"
    packed = folder / "pages.zx0"
    pages = np.frombuffer(data.ljust(BLOCK*FRAME, b"\0"), np.uint8).reshape(BLOCK, FRAME).T
    raw.write_bytes(pages.tobytes())
    subprocess.run([zx0, "-classic", raw, packed], check=True, stdout=subprocess.DEVNULL)
    result = packed.read_bytes()
    packed.unlink()
    return result


def resources(tracks, zx0, folder):
    if not 1 <= len(tracks) <= MAX_TRACKS:
        raise ValueError(f"Select 1 to {MAX_TRACKS} tracks")
    files = []
    keys = min(10, len(tracks))
    lines = [f"TRACK_COUNT = {len(tracks)}", f"KEY_COUNT = {keys}",
             f"PACKED = {PACKED}", f"DECODED = {DECODED}", f"BLOCK_BYTES = {BLOCK*FRAME}"]
    report = [["ID", "Track", "Frames", "Seconds", "Register bytes", "ZX0 bytes", "Allocated bytes"]]
    scene = BUILD / "SCENE.BIN"
    scene.write_bytes(screen(keys))
    files.append(scene)
    # MicroDOS has 40 boot sectors, four directory sectors and 2 KiB clusters.
    lba = 44 + scene.stat().st_size//1024
    for i, (name, song) in enumerate(tracks):
        frames = len(song)//FRAME
        if frames > 4 * BLOCKS_PER_BANK * BLOCK:
            raise ValueError(f"{name} exceeds one RAM disk ({4*BLOCKS_PER_BANK*BLOCK} frames)")
        lines.append(f"track_{i}:")
        payload = bytearray()
        for j, pos in enumerate(range(0, frames, BLOCK)):
            data = pack(zx0, folder, song[pos*FRAME:(pos+BLOCK)*FRAME])
            sector, skip = divmod(len(payload), 1024)
            count = ceil((skip+len(data))/1024)
            if PACKED + count*1024 > DECODED:
                raise ValueError(f"ZX0 block too large: {name}, block {j}")
            bank, slot = divmod(j, BLOCKS_PER_BANK)
            lines += [f"    .byte RAM_DISK_S{bank}, {slot*FRAME}",
                      f"    .word {min(BLOCK, frames-pos)}",
                      f"    .word {lba+sector}, {PACKED+skip}", f"    .byte {count}"]
            payload.extend(data)
        lines.append("    .byte 0")
        allocated = ceil(len(payload)/2048)*2048
        lba += allocated//1024
        if lba > 820:
            raise ValueError(f"One floppy cannot fit {name}; select fewer tracks")
        path = BUILD / f"T{i:02}.ZX0"
        path.write_bytes(payload)
        files.append(path)
        report.append([f"{i:02}", name, frames, f"{frames/50:.2f}", len(song), len(payload), allocated])
    lines += ["track_starts: .word " + ",".join(f"track_{i}" for i in range(len(tracks))),
              'scene_name: .text "SCENE   BIN"', "resources:",
              "    FDD_LOAD_PARAMS(scene_name, RAM_DISK_OFF_CMD, 0x8000, 32768)",
              "select_label: .byte " + ",".join(map(str, label(f"SELECT TRACK 0-{keys-1}"))),
              "loading_label: .byte " + ",".join(map(str, label("LOADING MUSIC"))), "labels:"]
    for i, (name, _) in enumerate(tracks):
        title = re.sub(r"[^A-Za-z0-9_ ()-]", " ", name)[:22]
        end = min(9, len(tracks)-1-i//10*10)
        lines.append("    .byte " + ",".join(map(str, label(f"{i:02} {title:<22}  0-{end}"))))
    with (BUILD / "tracks.csv").open("w", newline="") as out:
        csv.writer(out).writerows(report)
    write_tables(lines)
    return files


def tool(name, relative):
    sibling = HOME / relative
    if sibling.is_file():
        return sibling
    if name in os.environ and Path(os.environ[name]).is_file():
        return Path(os.environ[name]).resolve()
    raise FileNotFoundError(f"Missing {sibling}; set {name}")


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


def write_tables(lines):
    wave = [round(186 + 17*sin(i*tau/64) + 6*sin(i*tau/32)) for i in range(128)]
    lines.append("wave: .byte " + ",".join(map(str, wave)))
    (BUILD / "disk.asm").write_text("\n".join(lines) + "\n")


def build(paths, sampler=False):
    asm = tool("V6ASM", r"v6asm\target\release\v6asm.exe")
    fdd = tool("V6FDD", r"v6asm\target\release\v6fdd.exe")
    clang = tool("V6CLANG", r"v6clang\llvm-build\bin\clang.exe")
    gel = Path(os.environ.get("V6GEL", HOME / "v6gel")) / "engine"
    BUILD.mkdir(exist_ok=True)
    zx0 = tool("SALVADOR", r"arcade2\tools\local\zx0\salvador.exe")
    with TemporaryDirectory() as folder:
        files = resources(read_tracks(paths, sampler), zx0, Path(folder))

    def run(*args):
        subprocess.run(args, cwd=HERE, check=True)

    flags = ["-I", gel.resolve(), "-D", "STACK_MAIN_PROGRAM_ADDR=0x7ffe", "-f", "obj"]
    features = dict(FDD=1, CONTROLS=1, INTERRUPTIONS=1, MUSIC=0, CHARS=1,
                    HERO=0, ROOMS=0, VFX=0)
    run(asm, gel.resolve() / "v6.asm", *flags,
        *(f"-DV6_{k}={v}" for k, v in features.items()), "-o", BUILD / "v6.o")
    run(asm, "main.asm", *flags, "-o", BUILD / "main.o")
    rom = BUILD / "turbo.rom"
    run(clang, "-target", "i8080-unknown-v6clang", "-nostdlib", BUILD / "main.o",
        BUILD / "v6.o", r"-Wl,-Map,build\turbo.map", "-o", rom)
    end = re.search(r"(?m)^\s*([0-9a-f]+).*__bss_end =", (BUILD / "turbo.map").read_text())
    if not end or int(end[1], 16) > PACKED:
        raise ValueError("Program overlaps ZX0 input buffer")
    image = BUILD / "turbo.fdd"
    run(fdd, "--boot", rom, *(arg for p in files for arg in ("-i", p)), "-o", image)
    raw = image.read_bytes()
    pos = 44*1024
    for file in files:
        data = file.read_bytes()
        if raw[pos:pos+len(data)] != data:
            raise ValueError(f"Unexpected disk layout at {file.name}")
        pos += ceil(len(data)/2048)*2048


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
