"""Check AY writes, every decoded frame, packed RAM contents and PIT cadence."""
import csv
from pathlib import Path
import re
import socket
import struct
import subprocess
from tempfile import TemporaryDirectory
import time

import msgpack
import numpy as np
from PIL import Image

from v6turbosound.packed import FRAME, HOME, tool
from chips import RATE, render


def check_ay_writes(request, tick_entry, song, width):
    # Trace a short sample on the host instead of reading both chips on the 8080.
    with TemporaryDirectory() as folder:
        path = Path(folder) / "ay.txt"
        request(51, data=True)
        try:
            request(89, path=str(path))
            for _ in range(4):
                request(9)
        finally:
            request(90)
            request(51, data=False)
        lines = path.read_text().splitlines()
    checked = 0
    writes = []
    tick = None
    # HL holds the frame index immediately after LHLD ticks.
    marker = f"{tick_entry+3:06X}  "
    for i, line in enumerate(lines[:-1]):
        if lines[i+1].startswith("000038 "):
            continue  # Interrupt accepted before this instruction executed.
        if line.startswith(marker):
            if tick is not None:
                offset = tick % (len(song)//width) * width
                expected = []
                for chip in (1, 0):
                    expected.append((0x15, 0xfe+chip))
                    for reg in reversed(range(11)):
                        expected.extend([(0x15, reg), (0x14, song[offset+chip*11+reg])])
                if width > FRAME:
                    expected.extend(zip((10, 10, 9, 9), song[offset+FRAME:offset+width]))
                assert writes == expected, (tick, writes, expected)
                checked += 1
            tick = int(line.split("HL=")[1][:4], 16)
            writes = []
        elif line[8:13] in ("D3 14", "D3 15", "D3 0A", "D3 09"):
            writes.append((int(line[11:13], 16), int(line.split("A=")[1][:2], 16)))
    assert checked, "no complete TurboSound writes in emulator trace"


def check(sock, stream, output, hz, width, video=None):
    def request(cmd, **data):
        packet = msgpack.packb(dict(cmd=cmd, data=data))
        sock.sendall(struct.pack("<I", len(packet)) + packet)
        size, = struct.unpack("<I", stream.read(4))
        reply = msgpack.unpackb(stream.read(size), raw=False)
        assert reply["ok"], reply
        return reply.get("data")

    def run(frames):
        return request(50, haltExit=False, maxFrames=frames, maxCycles=0)

    def memory(addr, size):
        return bytes(request(93, addr=addr, len=size)["data"])

    symbols = {name: int(addr, 16) for addr, name in re.findall(
        r"^\s*([0-9a-f]+)\s+\w+\s+\w+\s+\d+\s+(\w+)\s*$",
        (output / "turbo.map").read_text(), re.M)}

    def value(name, size=1):
        return int.from_bytes(memory(symbols[name], size), "little")

    def reads():
        return request(24, driveIdx=0)["reads"]

    request(2)
    for key in (0x70, 0x71):
        request(47, scancode=key, action=1)
    request(5)
    run(220)
    rom = (output / "turbo.rom").read_bytes()
    assert memory(0x100, len(rom)) == rom, "firmware boot failed"
    for key in (0x70, 0x71):
        request(47, scancode=key, action=0)
    request(6)
    for _ in range(1500):
        state = run(1)
        if value("selection_ready"):
            break
    else:
        raise AssertionError(("boot stalled", state))
    idle = reads()
    run(100)
    assert reads() == idle and not value("ts_track")
    with (output / "tracks.csv").open() as source:
        tracks = list(csv.DictReader(source))
    audio = bytearray()
    for i, row in enumerate(tracks):
        print(i, row["Track"], flush=True)
        song = (output / f"T{i:02}.raw").read_bytes()
        length = len(song)//width
        assert length == int(row["Frames"])
        key = 0x27 if i == 10 else 48+i%10
        request(47, scancode=key, action=1)
        run(2)
        request(47, scancode=key, action=0)
        for _ in range(3000):
            state = run(1)
            if value("ts_track") == i+1 and not value("requested") and value("ticks", 2):
                break
        else:
            raise AssertionError(("selection stalled", i, state, value("requested")))
        # Compare the live RAM windows with the packed file, not the decoded pages.
        descriptor = value("ts_start", 2) + 4*width + 2
        resident = bytearray()
        for bank in range(8):
            sectors = memory(descriptor+3*bank+2, 1)[0]
            if not sectors:
                break
            base = 0x18000 if bank < 4 else 0x58000
            resident.extend(memory(base + (bank % 4)*65536, sectors*1024))
        assert resident == (output / f"T{i:02}.ZX0").read_bytes()
        if i == len(tracks)-1:
            request(98, driveIdx=0)
            assert not request(24, driveIdx=0)["mounted"]
        loaded = reads()
        start = value("ticks", 2)
        phase = value("draw_count") if "draw_count" in symbols else None
        if phase is None:
            screen = memory(0x8000, 32768)
        elapsed = seen = 0
        limit = 10*hz if video else length+32
        period = 3000000//hz
        while seen < limit:
            current = value("ticks", 2)
            count = (current-seen) & 65535
            assert count < 128, (seen, current, state)
            # The player reads one column of the GC pages per tick.
            # At most 96 future frames share each 256-byte page with this history.
            pages = memory(0x6000, width*256)
            for tick in range(seen, min(seen+count, limit)):
                actual = pages[tick % 256::256]
                offset = tick % length * width
                expected = song[offset:offset+width]
                assert actual == expected, (i, tick, actual.hex(), expected.hex())
                if video:
                    audio.extend(actual)
                snapshot = i == 0 and tick == 2*hz
                if snapshot or (video and tick % (hz//50) == 0):
                    if snapshot and phase is not None:
                        assert value("draw_count") != phase, "animation stalled"
                    raw = request(-3)
                    img = Image.frombytes("RGBA", (raw["width"], raw["height"]), raw["pixels"])
                    img = img.resize((256, 256), Image.Resampling.NEAREST)
                    if snapshot:
                        assert len(img.getcolors(256)) >= 8
                        img.save(output / "preview.png")
                    if video:
                        video.write(img.tobytes())
            seen += count
            assert abs((seen-start)*period-elapsed) < period+500, (i, seen, elapsed, state)
            if seen < limit:
                state = run(1 if video else 12)
                elapsed += state["cc"]
        if phase is None:
            assert memory(0x8000, 32768) == screen, "static screen changed during playback"
        check_ay_writes(request, symbols["ts_tick"], song, width)
        assert reads() == loaded
        print(f"  {seen} ticks, {(seen-start)*3000000/elapsed:.3f} Hz")
    request(47, scancode=48+i%10, action=1)
    run(12)
    request(47, scancode=48+i%10, action=0)
    assert 5 <= value("ticks", 2) <= 12*hz//50+2 and reads() == loaded, "RAM restart failed"
    return audio


def preview(connection, stream, output, hz, width):
    with TemporaryDirectory(dir=output) as folder:
        silent = Path(folder) / "video.mp4"
        ffmpeg = ["ffmpeg", "-v", "error", "-y"]
        with subprocess.Popen([*ffmpeg, "-f", "rawvideo", "-s", "256x256", "-r", "50",
                               "-pix_fmt", "rgba", "-i", "-", "-vf", "scale=768:768:flags=neighbor",
                               "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "14", silent],
                              stdin=subprocess.PIPE) as encoder:
            captured = check(connection, stream, output, hz, width, encoder.stdin)
        if encoder.returncode:
            raise subprocess.CalledProcessError(encoder.returncode, encoder.args)
        regs = np.frombuffer(captured, np.uint8).reshape(-1, width)
        chips = [np.pad(regs[:, i:i+11], ((0, 0), (0, 5))) for i in (0, 11)]
        if width > FRAME:
            chips.append(regs[:, FRAME:].view("<u2"))
        audio = render(hz, chips)
        assert np.max(np.abs(audio)) > 0
        subprocess.run([*ffmpeg, "-i", silent, "-f", "f32le", "-ar", str(RATE), "-ac", "1",
                        "-i", "-", "-c:v", "copy", "-ar", "48000", "-b:a", "192k",
                        output / "turbo.mp4"], input=audio.astype("<f4").tobytes(), check=True)


def run_disk(output, hz, video, width=FRAME):
    emulator = tool("V6EMUL", r"v6emul\build\release\app\v6emul.exe")
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    with subprocess.Popen([
        emulator, "--serve", "--tcp-port", str(port), "--frame-mode", "borderless",
        "--boot-rom", HOME / r"v6emul\res\boot\boots.bin", "--fdd", output / "turbo.fdd"
    ]) as process:
        try:
            for attempt in range(50):
                try:
                    connection = socket.create_connection(("127.0.0.1", port), timeout=30)
                    break
                except ConnectionRefusedError:
                    if process.poll() is not None or attempt == 49:
                        raise
                    time.sleep(0.05)
            with connection, connection.makefile("rb") as stream:
                if video:
                    preview(connection, stream, output, hz, width)
                else:
                    check(connection, stream, output, hz, width)
        finally:
            process.terminate()
