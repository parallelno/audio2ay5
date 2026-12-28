"""Pack and link the shared 50/100 Hz TurboSound player."""
import csv
from math import ceil, sin, tau
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .scenery import label, screen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = ROOT.parent
FRAME = 22
BANK = 32768
BANKS = 8
GEL = Path(os.environ.get("V6GEL", HOME / "v6gel")).resolve() / "engine"


def tool(name, relative):
    sibling = HOME / relative
    if sibling.is_file():
        return sibling
    if name in os.environ and Path(os.environ[name]).is_file():
        return Path(os.environ[name]).resolve()
    raise FileNotFoundError(f"Missing {sibling}; set {name}")


def gc_player(output):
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
    (output / "gc.asm").write_text(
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


def resources(tracks, zx0, folder, output, hz):
    scene = output / "SCENE.BIN"
    files = [scene]
    report = []
    tables = []
    lba = 76  # 40 boot + 4 directory + 32 graphics sectors
    for name, song in tracks:
        if len(report) == 17 or lba == 820:
            print("Floppy or selector full; ignoring remaining entries.")
            break
        frames, (banks, locations) = fit(song, zx0, folder)
        if frames*FRAME < len(song):
            print(f"RAM limit: cropped {name} from {len(song)/FRAME/hz:.2f}s to {frames/hz:.2f}s")
        payload = bytearray()
        loads = []
        for bank, data in enumerate(banks):
            count = ceil(len(data)/1024)
            a, b = mapping(bank)
            loads.append(f"    .byte {a},{b},{count}")
            payload.extend(data.ljust(count*1024, b"\0"))
        allocated = ceil(len(payload)/2048)*2048
        if lba+allocated//1024 > 820:
            print(f"Skipping {name}: needs {allocated} bytes, {(820-lba)*1024} left")
            continue
        i = len(report)
        tables += [f"track_{i}:", "    .word " + ",".join(str(addr) for _, addr in locations),
                   "    .byte " + ",".join(str(x) for bank, _ in locations for x in mapping(bank)),
                   f"    .word {lba}", *loads, "    .byte 0,0,0"]
        lba += allocated//1024
        packed = output / f"T{i:02}.ZX0"
        packed.write_bytes(payload)
        files.append(packed)
        (output / f"T{i:02}.raw").write_bytes(song[:frames*FRAME])
        report.append([f"{i:02}", name, frames, f"{frames/hz:.2f}", frames*FRAME,
                       sum(map(len, banks)), len(payload), allocated, len(song)//FRAME])
    if not report:
        raise ValueError("No songs selected for the floppy")
    with (output / "tracks.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["ID", "Track", "Frames", "Seconds", "Register bytes", "ZX0 bytes",
                         "RAM bytes", "Allocated bytes", "Original frames"])
        writer.writerows(report)
    count = len(report)
    keys = min(count, 10)
    scene.write_bytes(screen(keys))
    divisor = 1500000//hz
    lines = [f"TRACK_COUNT = {count}", f"KEY_COUNT = {keys}",
             f"PIT_DIVISOR = {divisor}", f"PIT_HIGH_LIMIT = {divisor//256+1}", *tables,
             "track_starts: .word " + ",".join(f"track_{i}" for i in range(count)),
             'scene_name: .text "SCENE   BIN"', "resources:",
             "    FDD_LOAD_PARAMS(scene_name, RAM_DISK_OFF_CMD, 0x8000, 32768)"]
    for symbol, text in [("select_label", f"{hz} HZ SELECT TRACK 0-{keys-1}"),
                         ("loading_label", "LOADING MUSIC")]:
        lines.append(f"{symbol}: .byte " + ",".join(map(str, label(text))))
    lines.append("labels:")
    for i, row in enumerate(report):
        title = re.sub(r"[^A-Za-z0-9_ ()-]", " ", row[1])[:22]
        end = min(9, count-1-i//10*10)
        lines.append("    .byte " + ",".join(map(str, label(f"{i:02} {title:<22}  0-{end}"))))
    wave = [round(186 + 17*sin(i*tau/64) + 6*sin(i*tau/32)) for i in range(128)]
    lines.append("wave: .byte " + ",".join(map(str, wave)))
    (output / "disk.asm").write_text("\n".join(lines) + "\n")
    return files


def build_disk(tracks, output, hz):
    asm = tool("V6ASM", r"v6asm\target\release\v6asm.exe")
    fdd = tool("V6FDD", r"v6asm\target\release\v6fdd.exe")
    clang = tool("V6CLANG", r"v6clang\llvm-build\bin\clang.exe")
    zx0 = tool("SALVADOR", r"arcade2\tools\local\zx0\salvador.exe")
    output.mkdir(exist_ok=True)
    gc_player(output)
    with TemporaryDirectory() as folder:
        files = resources(tracks, zx0, Path(folder), output, hz)

    def run(*args):
        subprocess.run(args, cwd=output.parent, check=True)

    flags = ["-I", GEL, "-D", "STACK_MAIN_PROGRAM_ADDR=0x7ffe", "-f", "obj"]
    features = dict(FDD=1, CONTROLS=1, INTERRUPTIONS=1, MUSIC=0, CHARS=1,
                    HERO=0, ROOMS=0, VFX=0)
    run(asm, GEL / "v6.asm", *flags,
        *(f"-DV6_{k}={v}" for k, v in features.items()), "-o", output / "v6.o")
    run(asm, "main.asm", *flags, "-I", output, "-I", HERE, "-o", output / "main.o")
    rom = output / "turbo.rom"
    run(clang, "-target", "i8080-unknown-v6clang", "-nostdlib", output / "main.o",
        output / "v6.o", r"-Wl,-Map,build\turbo.map", "-o", rom)
    end = re.search(r"(?m)^\s*([0-9a-f]+).*__bss_end =", (output / "turbo.map").read_text())
    if not end or int(end[1], 16) > 0x6000:
        raise ValueError("Program overlaps GC buffers")
    image = output / "turbo.fdd"
    run(fdd, "--boot", rom, *(arg for p in files for arg in ("-i", p)), "-o", image)
    raw = image.read_bytes()
    pos = 44*1024
    for file in files:
        data = file.read_bytes()
        if raw[pos:pos+len(data)] != data:
            raise ValueError(f"Unexpected disk layout at {file.name}")
        pos += ceil(len(data)/2048)*2048
