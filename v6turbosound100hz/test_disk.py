"""Check every 100 Hz chip readback and PIT cadence on the built floppy."""
import argparse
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

from build import BUILD, FRAME, HOME, HZ, tool
from chips import RATE, render


def check(sock, stream, video=None):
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
        (BUILD / "turbo.map").read_text(), re.M)}

    def value(name, size=1):
        return int.from_bytes(memory(symbols[name], size), "little")

    def reads():
        return request(24, driveIdx=0)["reads"]

    request(2)
    for key in (0x70, 0x71):
        request(47, scancode=key, action=1)
    request(5)
    run(220)
    rom = (BUILD / "turbo.rom").read_bytes()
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
    with (BUILD / "tracks.csv").open() as source:
        tracks = list(csv.DictReader(source))
    audio = bytearray()
    for i, row in enumerate(tracks):
        print(i, row["Track"], flush=True)
        song = (BUILD / f"T{i:02}.raw").read_bytes()
        length = len(song)//FRAME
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
        if i == len(tracks)-1:
            request(98, driveIdx=0)
            assert not request(24, driveIdx=0)["mounted"]
        loaded = reads()
        start = value("ticks", 2)
        elapsed = seen = 0
        limit = 10*HZ if video else length+32
        while seen < limit:
            current = value("ticks", 2)
            count = (current-seen) & 65535
            assert 0 < count < 32, (seen, current, state)
            ring = memory(0x7600, 1024)
            for tick in range(seen, min(seen+count, limit)):
                pos = (tick % 32)*32
                actual = ring[pos:pos+FRAME]
                offset = tick % length * FRAME
                expected = song[offset:offset+FRAME]
                assert actual == expected, (i, tick, actual.hex(), expected.hex())
                if video:
                    audio.extend(actual)
                    if tick % 2 == 0:
                        raw = request(-3)
                        img = Image.frombytes("RGBA", (raw["width"], raw["height"]), raw["pixels"])
                        video.write(img.resize((256, 256), Image.Resampling.NEAREST).tobytes())
            seen += count
            assert abs((seen-start)*30000-elapsed) < 30500, (i, seen, elapsed, state)
            if seen < limit:
                state = run(1 if video else 12)
                elapsed += state["cc"]
        assert reads() == loaded
        print(f"  {seen} ticks, {(seen-start)*3000000/elapsed:.3f} Hz")
    return audio


def preview(connection, stream):
    with TemporaryDirectory(dir=BUILD) as folder:
        silent = Path(folder) / "video.mp4"
        ffmpeg = ["ffmpeg", "-v", "error", "-y"]
        with subprocess.Popen([*ffmpeg, "-f", "rawvideo", "-s", "256x256", "-r", "50",
                               "-pix_fmt", "rgba", "-i", "-", "-vf", "scale=768:768:flags=neighbor",
                               "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "14", silent],
                              stdin=subprocess.PIPE) as encoder:
            captured = check(connection, stream, encoder.stdin)
        if encoder.returncode:
            raise subprocess.CalledProcessError(encoder.returncode, encoder.args)
        regs = np.frombuffer(captured, np.uint8).reshape(-1, 2, 11)
        chips = [np.pad(regs[:, i], ((0, 0), (0, 5))) for i in range(2)]
        audio = render(HZ, chips)
        assert np.max(np.abs(audio)) > 0
        subprocess.run([*ffmpeg, "-i", silent, "-f", "f32le", "-ar", str(RATE), "-ac", "1",
                        "-i", "-", "-c:v", "copy", "-ar", "48000", "-b:a", "192k",
                        BUILD / "turbo.mp4"], input=audio.astype("<f4").tobytes(), check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", action="store_true", help="record ten seconds per track")
    args = parser.parse_args()
    emulator = tool("V6EMUL", r"v6emul\build\release\app\v6emul.exe")
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    with subprocess.Popen([
        emulator, "--serve", "--tcp-port", str(port), "--frame-mode", "borderless",
        "--boot-rom", HOME / r"v6emul\res\boot\boots.bin", "--fdd", BUILD / "turbo.fdd"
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
                if args.video:
                    preview(connection, stream)
                else:
                    check(connection, stream)
        finally:
            process.terminate()
