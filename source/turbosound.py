"""Export two fixed-volume AY streams as an Ay_Emul PT3+PT3 Turbo Sound file."""

import struct
from pathlib import Path

import numpy as np

from chips import load


class ModuleFull(ValueError):
    """A PT3 capacity limit requires another part."""


def unpack_pt3(data):
    """Read the PT3 commands used by the exporter back into R0-R10."""
    def word(pos):
        return struct.unpack_from("<H", data, pos)[0]

    patterns = []
    for position in data[201:201+data[101]]:
        channels = []
        for ch in range(3):
            ptr = word(word(103) + 2*(position + ch))
            rows = []
            volume, sample, noise = 15, 1, 0
            while data[ptr]:
                op = data[ptr]
                ptr += 1
                if op == 0xb1 and data[ptr] == 1:
                    ptr += 1
                elif 0x20 <= op <= 0x3f:
                    noise = op & 31
                elif 0xd1 <= op <= 0xef:
                    sample = op - 0xd0
                elif 0xc1 <= op <= 0xcf:
                    volume = op & 15
                elif op == 3 and data[ptr] == 0x50:
                    base = word(105 + 2*sample)
                    line = data[ptr+1]
                    if line >= data[base+1]:
                        raise ValueError("invalid PT3 sample position")
                    ptr += 2
                    offset = base + 2 + 4*line
                    period = (0xc22 + word(offset+2)) & 4095
                    flags = data[offset+1]
                    rows.append((period, noise, ((flags >> 4) & 9) << ch,
                                 volume if flags & 15 else 0))
                else:
                    raise ValueError(f"unexpected PT3 opcode {op}")
            channels.append(rows)
        for row in zip(*channels, strict=True):
            periods = [b for p, *_ in row for b in (p & 255, p >> 8)]
            patterns.append([*periods, row[0][1], sum(v[2] for v in row), *(v[3] for v in row)])
    return np.array(patterns)


def module(regs: np.ndarray, title: str) -> bytes:
    patterns = (len(regs) + 63) // 64
    if not 1 <= patterns <= 85:
        raise ValueError("PT3 requires 1 to 5440 frames; split the song into shorter sections")
    table = 202 + patterns
    data = bytearray(table + 6 * patterns)
    name = title.encode("ascii", "replace")[:32].ljust(32)
    data[:99] = (b"ProTracker 3.6 compilation of " + name + b" by audio2ay5").ljust(99)
    struct.pack_into("<BBBBH", data, 99, 0, 1, patterns, 0, table)
    data[201:table] = bytes(range(0, 3 * patterns, 3)) + b"\xff"

    def point(offset: int) -> None:
        if len(data) > 65535:
            raise ModuleFull("PT3 module exceeds 65535 bytes; split the song into shorter sections")
        struct.pack_into("<H", data, offset, len(data))

    point(169)
    data.extend(b"\x00\x01\x00")  # neutral ornament
    samples = {}
    for pat in range(patterns):
        for ch in range(3):
            point(table + pat * 6 + ch * 2)
            data.extend(b"\xb1\x01")  # read a new note every tick
            last_sample = last_volume = 0
            for row in regs[pat*64:(pat+1)*64]:
                if ch == 0:
                    data.append(0x20 + int(row[6]))
                period = int(row[ch*2]) + 256 * int(row[ch*2+1])
                gates = (int(row[7]) >> ch) & 9
                volume = int(row[8+ch])
                # PT3 effect 3 selects a sample line. Each line adjusts C-1
                # by an exact period delta, avoiding semitone quantization.
                key = (period, gates, bool(volume))
                index = samples.setdefault(key, len(samples))
                sample, line = divmod(index, 128)
                if sample >= 31:
                    raise ModuleFull("too many distinct PT3 sample lines")
                if sample + 1 != last_sample:
                    data.append(0xd1 + sample)
                    last_sample = sample + 1
                if volume and volume != last_volume:
                    data.append(0xc0 + volume)
                    last_volume = volume
                data.extend((3, 0x50, line))
            data.append(0)

    lines = list(samples)
    for start in range(0, len(lines), 128):
        point(107 + 2 * (start // 128))
        bank = lines[start:start+128]
        data.extend((0, len(bank)))
        for period, gates, audible in bank:
            flags = (gates << 4) | (15 if audible else 0)
            data.extend(struct.pack("<BBh", 1, flags, period - 0xC22))
    if len(data) > 65535:
        raise ModuleFull("PT3 module exceeds 65535 bytes; split the song into shorter sections")
    return bytes(data)


def pack_ts(streams: list[np.ndarray], title: str) -> bytes:
    a, b = (module(regs, title) for regs in streams)
    footer = struct.pack("<4sH4sH4s", b"PT3!", len(a), b"PT3!", len(b), b"02TS")
    return a + b + footer


def song_parts(streams: list[np.ndarray], title: str) -> list[bytes]:
    count = len(streams[0])
    if not count or len(streams) != 2 or len(streams[1]) != count:
        raise ValueError("expected two nonempty, synchronized AY streams")
    parts = (count + 5439) // 5440
    while True:
        try:
            result = []
            for i in range(parts):
                start, end = i * count // parts, (i + 1) * count // parts
                name = title if parts == 1 else f"{i+1:02d}/{parts:02d} {title}"
                result.append(pack_ts([s[start:end] for s in streams], name))
            return result
        except ModuleFull:
            if parts >= count:
                raise
            parts += 1


def export_ts(src: Path, dest: Path) -> None:
    if dest.suffix.lower() != ".ts":
        raise ValueError("Turbo Sound output requires a .ts extension")
    hz, streams = load(src, "dual")
    if hz != 50:
        raise ValueError("Turbo Sound requires two 50 Hz synth streams")
    data = pack_ts(streams, src.stem)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
