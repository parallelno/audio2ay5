"""Boot the floppy and check autoplay and numeric key selection in v6emul."""
import argparse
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

from build import (BUILD, DEFAULT, FRAME, HOME, SAMPLER, BLOCK, BLOCKS_PER_BANK,
                   collection, read_tracks, tool)
from chips import RATE, render


def check(sock, stream, video, args):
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

    def picture():
        raw = request(-3)
        img = Image.frombytes("RGBA", (raw["width"], raw["height"]), raw["pixels"])
        return img.resize((256, 256), Image.Resampling.NEAREST)

    symbols = {name: int(addr, 16) for addr, name in re.findall(
        r"^\s*([0-9a-f]+)\s+\w+\s+\w+\s+\d+\s+(\w+)\s*$",
        (BUILD / "turbo.map").read_text(), re.M)}

    request(2)
    for i in (1, 2, 3):
        assert not request(24, driveIdx=i)["mounted"]
    for key in (0x70, 0x71):
        request(47, scancode=key, action=1)
    request(5)
    run(220)
    rom = (BUILD / "turbo.rom").read_bytes()
    assert memory(0x100, len(rom)) == rom, "firmware boot failed"
    for key in (0x70, 0x71):
        request(47, scancode=key, action=0)
    request(6)

    def value(name):
        return memory(symbols[name], 1)[0]

    def reads():
        return request(24, driveIdx=0)["reads"]

    for _ in range(1500):
        state = run(1)
        if value("selection_ready"):
            break
    else:
        raise AssertionError(("loading stalled", state))

    idle_reads = reads()
    run(300)
    assert reads() == idle_reads and not value("ts_track") and not value("draw_count")
    paths = collection() if args.collection else SAMPLER if args.sampler else DEFAULT
    tracks = read_tracks(paths, args.sampler)

    def verify(track, offset, tick):
        song = tracks[track][1]
        actual = value("ts_track")
        data = memory(symbols["registers"], FRAME+1)
        expected = song[offset*FRAME:(offset+1)*FRAME]
        assert (actual, data[:-1], data[-1]) == (track+1, expected, (tick+1) % 256), (
            track, offset, actual, data, expected, tick)
        return data[:-1]

    def select(key, track):
        before = reads()
        restart = value("ts_track") == track+1
        request(47, scancode=key, action=1)
        run(1)
        request(47, scancode=key, action=0)
        for _ in range(1800):
            if not value("requested") and value("ts_track") == track+1 and value("draw_count") == 1:
                assert (reads() == before) == restart
                return
            state = run(1)
        raise AssertionError(("selection stalled", track, value("requested"), state))

    captured = bytearray()
    for i, (name, song) in enumerate(tracks):
        print(f"{i:02} {name}", flush=True)
        key = 0x27 if i == 10 else 48+i%10
        select(key, i)
        loaded = reads()
        length = len(song)//FRAME
        # The complete song must already be resident at the first AY frame.
        for block, offset in enumerate(range(0, length, BLOCK)):
            bank, slot = divmod(block, BLOCKS_PER_BANK)
            raw = memory(0x50000 + bank*65536 + slot*BLOCK*FRAME, BLOCK*FRAME)
            decoded = np.frombuffer(raw, np.uint8).reshape(FRAME, BLOCK).T.tobytes()
            expected = song[offset*FRAME:(offset+BLOCK)*FRAME]
            assert decoded[:len(expected)] == expected, (i, block)
        for offset in range(500):
            if offset:
                run(1)
            row = verify(i, offset % length, offset)
            snapshot = not i and offset == 97
            if video or snapshot:
                img = picture()
                if video:
                    captured.extend(row)
                    video.write(img.tobytes())
                if snapshot:
                    img.save(BUILD / "preview.png")
                    assert len(img.getcolors(256)) >= 8
                    levels = row[8:11] + row[19:22]
                    for col, volume in zip((3, 7, 11, 18, 22, 26), levels):
                        assert memory(0x8020 + col*256, 90)[::6] == b"\xff"*volume + bytes(15-volume)
        if not video and length >= 500:
            elapsed = 499
            for offset in [*range(512, length, BLOCK), length-1, length]:
                if offset > elapsed:
                    run(offset-elapsed)
                    elapsed = offset
                verify(i, offset % length, offset)
        assert reads() == loaded, f"Track {i} accessed the floppy during playback"

    last = len(tracks)-1
    events = [(0x27, 0), (0x25, last)]
    if last >= 10:
        request(47, scancode=57, action=1)  # No track 19.
        run(1)
        request(47, scancode=57, action=0)
        tick = 500 if video or length < 500 else length+1
        verify(last, tick % length, tick)
        assert reads() == loaded
        events += [(0x20, last-10), (0x20, last)]
    for key, i in [*events, (0x27, 0)]:
        select(key, i)
        verify(i, 0, 0)
    request(98, driveIdx=0)
    assert not request(24, driveIdx=0)["mounted"]
    length = len(tracks[0][1])//FRAME
    run(length-1)
    verify(0, length-1, length-1)
    run(1)
    verify(0, 0, length)
    request(47, scancode=48, action=1)
    run(2)
    verify(0, 0, 0)
    run(10)
    request(47, scancode=48, action=0)
    verify(0, 10, 10)
    print("Full-song preloading, switching, disk-free playback, looping and restart passed.")
    return captured


def preview(connection, stream, args):
    with TemporaryDirectory(dir=BUILD) as folder:
        silent = Path(folder) / "video.mp4"
        ffmpeg = ["ffmpeg", "-v", "error", "-y"]
        with subprocess.Popen([*ffmpeg, "-f", "rawvideo", "-s", "256x256", "-r", "50",
                               "-pix_fmt", "rgba", "-i", "-", "-vf", "scale=768:768:flags=neighbor",
                               "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "14", silent],
                              stdin=subprocess.PIPE) as encoder:
            captured = check(connection, stream, encoder.stdin, args)
        if encoder.returncode:
            raise subprocess.CalledProcessError(encoder.returncode, encoder.args)
        regs = np.frombuffer(captured, np.uint8).reshape(-1, 2, 11)
        chips = [np.pad(regs[:, i], ((0, 0), (0, 5))) for i in range(2)]
        audio = render(50, chips)
        assert np.max(np.abs(audio)) > 0
        subprocess.run([*ffmpeg, "-i", silent, "-f", "f32le", "-ar", str(RATE), "-ac", "1",
                        "-i", "-", "-c:v", "copy", "-ar", "48000", "-b:a", "192k",
                        BUILD / "turbo.mp4"], input=audio.astype("<f4").tobytes(), check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sampler", action="store_true", help="check the ten-track sampler")
    mode.add_argument("--collection", action="store_true", help="check the fdd_tracks.txt floppy")
    parser.add_argument("--video", action="store_true", help="also record build/turbo.mp4")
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
                    preview(connection, stream, args)
                else:
                    check(connection, stream, None, args)
        finally:
            process.terminate()
