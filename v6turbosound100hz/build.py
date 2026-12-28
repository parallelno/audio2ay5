"""Build the 100 Hz TurboSound floppy from original audio, not 50 Hz exports."""
import argparse
import csv
from math import ceil, sin, tau
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from scenery import label, screen

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
ROOT = HERE.parent
HOME = ROOT.parent
sys.path.insert(0, str(ROOT / "source"))
from audio2ay import decode
from encode import synth

HZ = 100
FRAME = 22
BANK = 32768
BANKS = 8
PLAYLIST = ROOT / "fdd_tracks100hz.txt"
GEL = Path(os.environ.get("V6GEL", HOME / "v6gel")).resolve() / "engine"


def tool(name, relative):
    sibling = HOME / relative
    if sibling.is_file():
        return sibling
    if name in os.environ and Path(os.environ[name]).is_file():
        return Path(os.environ[name]).resolve()
    raise FileNotFoundError(f"Missing {sibling}; set {name}")


def gc_player():
    # Import v6gel's actual task setup, scheduler and resumable ZX0 decoder.
    # The default 14-register front end and single-bank layout don't apply.
    source = (GEL / "sound" / "v6_gc.asm").read_text(encoding="utf-8")
    start = source.index("v6_gc_tasks_init:")
    end = source.index("@exit:", start)
    macro = source.index(".macro GC_AY_UPDATE_REG", end)
    body = source[start:end]
    body, changes = re.subn(r"(?m)^[ \t]*ei[ \t]*$", "", body)
    if changes != 1 or "v6_gc_unpack:" not in body:
        raise ValueError("Unsupported v6gel GC task layout")
    # Stay DI during priming. At EOF the saved ZX0 offset is already popped;
    # rewind only this stream, retaining BC (the circular output position).
    (BUILD / "gc.asm").write_text(
        ".opt\n" + body + "@exit:\ngc_rewind:\n    lxi d, 0\n    jmp v6_gc_unpack\n"
        + source[macro:source.index(".endopt", macro)] + ".endopt\n", encoding="utf-8")


def pack(song, zx0, folder):
    raw, packed = folder / "reg", folder / "reg.zx0"
    streams = []
    for reg in range(FRAME):
        raw.write_bytes(song[reg::FRAME])
        subprocess.run([zx0, "-classic", "-w", "256", raw, packed], check=True,
                       stdout=subprocess.DEVNULL)
        streams.append(packed.read_bytes())
        packed.unlink()
    # A GC task uses LDAX, so its whole stream must fit one mapped window.
    banks = []
    locations = [None] * FRAME
    for reg in sorted(range(FRAME), key=lambda i: -len(streams[i])):
        data = streams[reg]
        if len(data) > BANK:
            return None
        bank = next((i for i, b in enumerate(banks) if len(b)+len(data) <= BANK), len(banks))
        if bank == BANKS:
            return None
        if bank == len(banks):
            banks.append(bytearray())
        locations[reg] = (bank, 0x8000 + len(banks[bank]))
        banks[bank].extend(data)
    return banks, locations


def fit(song, zx0, folder):
    frames = len(song)//FRAME
    if not frames:
        raise ValueError("Empty audio")
    result = pack(song, zx0, folder)
    if result is not None:
        return frames, result
    low, high = 0, frames
    while high-low > 1:
        mid = (low+high)//2
        candidate = pack(song[:mid*FRAME], zx0, folder)
        if candidate is None:
            high = mid
        else:
            low, result = mid, candidate
    if result is None:
        raise ValueError("Cannot fit even one frame in RAM")
    return low, result


def mapping(bank):
    cmd = 0xe0 | (bank % 4)
    return (0, cmd) if bank < 4 else (cmd, 0)


def resources(paths, zx0, folder):
    scene = BUILD / "SCENE.BIN"
    files = [scene]
    report = []
    tables = []
    lba = 76  # 40 boot + 4 directory + 32 graphics sectors
    for path in paths:
        if len(report) == 17 or lba == 820:
            print("Floppy or selector full; ignoring remaining entries.")
            break
        print(f"100 Hz: {path.name}", flush=True)
        song = synth(decode(path), "dual", hz=HZ).astype("uint8").tobytes()
        frames, (banks, locations) = fit(song, zx0, folder)
        if frames*FRAME < len(song):
            print(f"RAM limit: cropped {path.name} to {frames/HZ:.2f} seconds")
        payload = bytearray()
        loads = []
        for bank, data in enumerate(banks):
            count = ceil(len(data)/1024)
            a, b = mapping(bank)
            loads.append(f"    .byte {a},{b},{count}")
            payload.extend(data.ljust(count*1024, b"\0"))
        allocated = ceil(len(payload)/2048)*2048
        if lba+allocated//1024 > 820:
            print(f"Skipping {path.name}: needs {allocated} bytes, {(820-lba)*1024} left")
            continue
        i = len(report)
        name = path.stem
        if path.parent.name in ("long_chiptunes", "long_real"):
            name = path.parent.name[5:] + " " + name
        tables += [f"track_{i}:", "    .word " + ",".join(str(addr) for _, addr in locations),
                   "    .byte " + ",".join(str(x) for bank, _ in locations for x in mapping(bank)),
                   f"    .word {lba}", *loads, "    .byte 0,0,0"]
        lba += allocated//1024
        packed = BUILD / f"T{i:02}.ZX0"
        packed.write_bytes(payload)
        files.append(packed)
        (BUILD / f"T{i:02}.raw").write_bytes(song[:frames*FRAME])
        report.append([f"{i:02}", name, frames, f"{frames/HZ:.2f}", frames*FRAME,
                       sum(map(len, banks)), len(payload), allocated, len(song)//FRAME])
    if not report:
        raise ValueError("No songs selected for the floppy")
    with (BUILD / "tracks.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["ID", "Track", "Frames", "Seconds", "Register bytes", "ZX0 bytes",
                         "RAM bytes", "Allocated bytes", "Original frames"])
        writer.writerows(report)
    count = len(report)
    keys = min(count, 10)
    scene.write_bytes(screen(keys))
    lines = [f"TRACK_COUNT = {count}", f"KEY_COUNT = {keys}", *tables,
             "track_starts: .word " + ",".join(f"track_{i}" for i in range(count)),
             'scene_name: .text "SCENE   BIN"', "resources:",
             "    FDD_LOAD_PARAMS(scene_name, RAM_DISK_OFF_CMD, 0x8000, 32768)"]
    for symbol, text in [("select_label", f"100 HZ SELECT TRACK 0-{keys-1}"),
                         ("loading_label", "LOADING MUSIC")]:
        lines.append(f"{symbol}: .byte " + ",".join(map(str, label(text))))
    lines.append("labels:")
    for i, row in enumerate(report):
        title = re.sub(r"[^A-Za-z0-9_ ()-]", " ", row[1])[:22]
        end = min(9, count-1-i//10*10)
        lines.append("    .byte " + ",".join(map(str, label(f"{i:02} {title:<22}  0-{end}"))))
    wave = [round(186 + 17*sin(i*tau/64) + 6*sin(i*tau/32)) for i in range(128)]
    lines.append("wave: .byte " + ",".join(map(str, wave)))
    (BUILD / "disk.asm").write_text("\n".join(lines) + "\n")
    return files


def build(paths):
    asm = tool("V6ASM", r"v6asm\target\release\v6asm.exe")
    fdd = tool("V6FDD", r"v6asm\target\release\v6fdd.exe")
    clang = tool("V6CLANG", r"v6clang\llvm-build\bin\clang.exe")
    zx0 = tool("SALVADOR", r"arcade2\tools\local\zx0\salvador.exe")
    BUILD.mkdir(exist_ok=True)
    gc_player()
    with TemporaryDirectory() as folder:
        files = resources(paths, zx0, Path(folder))
    link(files, asm, fdd, clang)


def link(files, asm, fdd, clang):
    def run(*args):
        subprocess.run(args, cwd=HERE, check=True)

    flags = ["-I", GEL, "-D", "STACK_MAIN_PROGRAM_ADDR=0x7ffe", "-f", "obj"]
    features = dict(FDD=1, CONTROLS=1, INTERRUPTIONS=1, MUSIC=0, CHARS=1,
                    HERO=0, ROOMS=0, VFX=0)
    run(asm, GEL / "v6.asm", *flags,
        *(f"-DV6_{k}={v}" for k, v in features.items()), "-o", BUILD / "v6.o")
    run(asm, "main.asm", *flags, "-o", BUILD / "main.o")
    rom = BUILD / "turbo.rom"
    run(clang, "-target", "i8080-unknown-v6clang", "-nostdlib", BUILD / "main.o",
        BUILD / "v6.o", r"-Wl,-Map,build\turbo.map", "-o", rom)
    end = re.search(r"(?m)^\s*([0-9a-f]+).*__bss_end =", (BUILD / "turbo.map").read_text())
    if not end or int(end[1], 16) > 0x6000:
        raise ValueError("Program overlaps GC buffers")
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
    parser.add_argument("tracks", nargs="*", type=Path)
    args = parser.parse_args()
    build(args.tracks or [ROOT / line.strip() for line in PLAYLIST.read_text(
        encoding="utf-8-sig").splitlines() if line.strip() and not line.lstrip().startswith("#")])
