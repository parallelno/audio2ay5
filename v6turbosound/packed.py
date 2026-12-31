"""Pack and link the shared 50/100 Hz TurboSound player."""
import csv
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from math import ceil, sin, tau
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile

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


def cached(output, stage, data, dependencies, produce):
    start = perf_counter()
    key = sha256(data)
    for digest in dependencies:
        key.update(digest)
    cache = output / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"{stage}-{key.hexdigest()}.zip"
    if path.exists():
        with ZipFile(path) as archive:
            values = [archive.read(entry) for entry in archive.infolist()]
        status = "cache hit"
    else:
        print(f"  {stage}...", flush=True)
        values = produce()
        with TemporaryDirectory(dir=cache) as tmp:
            temp = Path(tmp) / path.name
            with ZipFile(temp, "w") as archive:
                for i, value in enumerate(values):
                    archive.writestr(str(i), value)
            temp.replace(path)
        status = "built"
    print(f"  {stage}: {status}, {perf_counter()-start:.2f}s", flush=True)
    return values


def compress(song, zx0, folder, pool):
    def register(reg):
        raw, packed = folder / f"reg{reg}", folder / f"reg{reg}.zx0"
        raw.write_bytes(song[reg::FRAME])
        subprocess.run([zx0, "-classic", "-w", "256", raw, packed], check=True,
                       stdout=subprocess.DEVNULL)
        data = packed.read_bytes()
        packed.unlink()
        return data

    return list(pool.map(register, range(FRAME)))


def layout(streams, capacity=BANK, *, banks_limit=BANKS):
    # A GC task uses LDAX, so its whole stream must fit one mapped window.
    banks = []
    locations = [None] * FRAME
    for reg in sorted(range(FRAME), key=lambda i: -len(streams[i])):
        size = len(streams[reg])
        if size > capacity:
            return None
        bank = next((i for i, used in enumerate(banks) if used+size <= capacity), len(banks))
        if bank == banks_limit:
            return None
        if bank == len(banks):
            banks.append(0)
        locations[reg] = (bank, 0x8000 + banks[bank])
        banks[bank] += size
    return banks, locations


def required_window(streams):
    # Estimate the limiting bank, including space lost to unsplittable streams.
    low, high = 0, sum(map(len, streams))
    while high-low > 1:
        mid = (low+high)//2
        if layout(streams, mid) is None:
            low = mid
        else:
            high = mid
    return high


def fit(song, zx0, folder):
    frames = len(song)//FRAME
    if not frames:
        raise ValueError("Empty audio")
    low, high = 0, frames+1
    result = None
    probe = frames
    with ThreadPoolExecutor(max_workers=min(FRAME, os.cpu_count() or 1)) as pool:
        while high-low > 1:
            start = perf_counter()
            streams = compress(song[:probe*FRAME], zx0, folder, pool)
            fits = layout(streams) is not None
            print(f"    {probe} frames: {'fits' if fits else 'over RAM limit'} "
                  f"({perf_counter()-start:.2f}s)", flush=True)
            if fits:
                low, result = probe, streams
            else:
                high = probe
            if high-low <= 1:
                break
            # Project the measured compression ratio onto a real bank. Fall
            # back to bisection if the projection is outside the open interval.
            estimate = probe*BANK//required_window(streams)
            probe = estimate if low < estimate < high else (low+high)//2
    if result is None:
        raise ValueError("Cannot fit even one frame in RAM")
    return [str(low).encode(), *result]


def mapping(bank):
    cmd = 0xe0 | (bank % 4)
    return (cmd, 0) if bank < 4 else (0, cmd)


def bank_port(bank):
    return (0x10, 0x11, 0x20)[bank//4], 0xe0 | (bank % 4)


def resources(tracks, zx0, folder, output, hz, artwork, full_song):
    scene = output / "SCENE.BIN"
    files = [scene]
    report = []
    tables = []
    mapper = bank_port if full_song else mapping
    lba = 76  # 40 boot + 4 directory + 32 graphics sectors
    dependencies = [sha256(path.read_bytes()).digest() for path in (Path(__file__), zx0)]
    for name, song in tracks:
        if len(report) == 17 or lba == 820:
            print("Floppy or selector full; ignoring remaining entries.")
            break
        print(f"Packing {name}", flush=True)
        if not full_song:
            count, *streams = cached(output.parent, f"ZX0-{hz}hz", song, dependencies,
                                     lambda: fit(song, zx0, folder))
            frames = int(count)
            sizes, locations = layout(streams)
        else:
            frames = len(song)//FRAME
            with ThreadPoolExecutor(max_workers=min(FRAME, os.cpu_count() or 1)) as pool:
                streams = compress(song, zx0, folder, pool)
            placement = layout(streams, banks_limit=12)
            if not placement:
                raise ValueError("Full song does not fit three RAM disks")
            sizes, locations = placement
        banks = [bytearray(size) for size in sizes]
        for (bank, addr), data in zip(locations, streams, strict=True):
            offset = addr - 0x8000
            banks[bank][offset:offset+len(data)] = data
        if frames*FRAME < len(song):
            print(f"RAM limit: cropped {name} from {len(song)/FRAME/hz:.2f}s to {frames/hz:.2f}s")
        payload = bytearray()
        loads = []
        for bank, data in enumerate(banks):
            count = ceil(len(data)/1024)
            a, b = mapper(bank)
            loads.append(f"    .byte {a},{b},{count}")
            payload.extend(data.ljust(count*1024, b"\0"))
        allocated = ceil(len(payload)/2048)*2048
        if lba+allocated//1024 > 820:
            print(f"Skipping {name}: needs {allocated} bytes, {(820-lba)*1024} left")
            continue
        i = len(report)
        tables += [f"track_{i}:", "    .word " + ",".join(str(addr) for _, addr in locations),
                   "    .byte " + ",".join(str(x) for bank, _ in locations for x in mapper(bank)),
                   f"    .word {lba}", *loads, "    .byte 0,0,0"]
        lba += allocated//1024
        packed = output / f"T{i:02}.ZX0"
        packed.write_bytes(payload)
        files.append(packed)
        (output / f"T{i:02}.raw").write_bytes(song[:frames*FRAME])
        report.append([f"{i:02}", name, frames, f"{frames/hz:.2f}", frames*FRAME,
                       sum(map(len, banks)), len(payload), allocated, len(song)//FRAME,
                       ceil(len(banks)/4)])
    if not report:
        raise ValueError("No songs selected for the floppy")
    with (output / "tracks.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["ID", "Track", "Frames", "Seconds", "Register bytes", "ZX0 bytes",
                         "RAM bytes", "Allocated bytes", "Original frames", "RAM disks"])
        writer.writerows(report)
    count = len(report)
    keys = min(count, 10)
    scene.write_bytes(screen(keys) if artwork is None else artwork)
    divisor = 1500000//hz
    # At high rates, cap graphics work even when the PIT has ample time.
    slices = 14 if hz == 50 else 4
    lines = [f"TRACK_COUNT = {count}", f"KEY_COUNT = {keys}",
             f"PIT_DIVISOR = {divisor}", f"PIT_HIGH_LIMIT = {divisor//256+1}",
             f"DRAW_SLICES = {slices}", *tables,
             "track_starts: .word " + ",".join(f"track_{i}" for i in range(count)),
             'scene_name: .text "SCENE   BIN"', "resources:",
             "    FDD_LOAD_PARAMS(scene_name, RAM_DISK_OFF_CMD, 0x8000, 32768)"]
    if full_song:
        (output / "disk.asm").write_text("\n".join(lines) + "\n")
        return files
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


def build_disk(tracks, output, hz, *, static=False, standalone_main=None, artwork=None):
    start = perf_counter()
    asm = tool("V6ASM", r"v6asm\target\release\v6asm.exe")
    fdd = tool("V6FDD", r"v6asm\target\release\v6fdd.exe")
    clang = tool("V6CLANG", r"v6clang\llvm-build\bin\clang.exe")
    zx0 = tool("SALVADOR", r"arcade2\tools\local\zx0\salvador.exe")
    output.mkdir(parents=True, exist_ok=True)
    gc_player(output)
    with TemporaryDirectory() as folder:
        files = resources(tracks, zx0, Path(folder), output, hz, artwork, standalone_main is not None)
    link_start = perf_counter()
    print("Assembling player and writing floppy...", flush=True)

    def run(*args):
        subprocess.run(args, cwd=output, check=True)

    flags = ["-I", GEL, "-D", "STACK_MAIN_PROGRAM_ADDR=0x7ffe", "-f", "obj"]
    features = dict(FDD=1, CONTROLS=1, INTERRUPTIONS=1, MUSIC=0, CHARS=1,
                    HERO=0, ROOMS=0, VFX=0)
    run(asm, GEL / "v6.asm", *flags,
        *(f"-DV6_{k}={v}" for k, v in features.items()), "-o", output / "v6.o")
    run(asm, standalone_main or HERE / "main.asm", *flags, "-I", output, "-I", HERE, f"-DHZ={hz}",
        f"-DBANK_PORTS={int(standalone_main is not None)}",
        f"-DANIMATE={int(not static)}",
        "-o", output / "main.o")
    rom = output / "turbo.rom"
    run(clang, "-target", "i8080-unknown-v6clang", "-nostdlib", output / "main.o",
        output / "v6.o", "-Wl,-Map,turbo.map", "-o", rom)
    end = re.search(r"(?m)^\s*([0-9a-f]+).*__bss_end =", (output / "turbo.map").read_text())
    buffer_start = 0x4000 if standalone_main is not None else 0x6000
    if not end or int(end[1], 16) > buffer_start:
        raise ValueError("Program overlaps graphics or GC buffers")
    image = output / "turbo.fdd"
    run(fdd, "--boot", rom, *(arg for p in files for arg in ("-i", p)), "-o", image)
    raw = image.read_bytes()
    pos = 44*1024
    for file in files:
        data = file.read_bytes()
        if raw[pos:pos+len(data)] != data:
            raise ValueError(f"Unexpected disk layout at {file.name}")
        pos += ceil(len(data)/2048)*2048
    print(f"Floppy: {perf_counter()-link_start:.2f}s; total: {perf_counter()-start:.2f}s")
