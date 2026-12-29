"""Vector-06C sound model and uncompressed, frame-major YM6 I/O."""

import ctypes
import os
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

AY_CLOCK = 1_750_000
PIT_CLOCK = 1_500_000
RATE = 50_000
SYNTH_RATES = (50, 100, 200, 250, 400)
PROFILES = {"dac": RATE, "stream": 10_000, "synth": 50}
LEVEL = np.array([0, 137, 205, 291, 423, 618, 847, 1369, 1691, 2647,
                  3527, 4499, 5704, 6873, 8482, 10000])
MODES = ("ay", "dual", "dual-pit")
HEADER = struct.Struct(">12sIIHIHIH")
MAGIC = b"YM6!LeOnArD!"


def paths(path: Path, mode: str) -> list[Path]:
    if path.suffix.lower() != ".ym":
        raise ValueError("use a .ym path for the first AY")
    return [path, path.with_suffix(".ay2.ym"), path.with_suffix(".pit")][:MODES.index(mode)+1]


def save(path: Path, mode: str, hz: int, frames: np.ndarray) -> None:
    header = HEADER.pack(MAGIC, len(frames), 0, 0, AY_CLOCK, hz, 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    for i, dest in enumerate(paths(path, mode)):
        with dest.open("wb") as out:
            if i == 2:
                out.write(b"PIT4" + struct.pack("<HI", hz, len(frames)))
                out.write(frames[:, -1].astype("<u2").tobytes())
                continue
            out.write(header + b"audio2ay5\0\0\0")
            regs = np.zeros((len(frames), 16), dtype=np.uint8)
            regs[:, 13] = 255  # do not restart the envelope
            if hz != 50:
                regs[:, 7] = 63
                regs[:, 8:11] = frames[:, i*3:i*3+3]
            else:
                regs[:, :11] = frames[:, i*11:i*11+11]
            out.write(regs.tobytes())
            out.write(b"End!")


def load(path: Path, mode: str) -> tuple[int, list[np.ndarray]]:
    streams = []
    hz = count = 0
    for i, src in enumerate(paths(path, mode)):
        data = src.read_bytes()
        if i == 2:
            if (data[:10] != b"PIT4" + struct.pack("<HI", hz, count)
                    or len(data) != 10 + count * 2):
                raise ValueError(f"invalid or mismatched timer: {src}")
            pit = np.frombuffer(data, "<u2", offset=10)
            if np.any(pit < 2) or (hz != 50 and np.any(pit > PIT_CLOCK // hz)):
                raise ValueError("invalid timer count")
            streams.append(pit)
            continue
        if len(data) < HEADER.size:
            raise ValueError(f"truncated YM: {src}")
        magic, n, flags, drums, clock, rate, _, extra = HEADER.unpack_from(data)
        if (magic != MAGIC or drums or flags not in (0, 1) or clock != AY_CLOCK
                or rate not in PROFILES.values() or not n):
            raise ValueError(f"expected audio2ay5 YM6: {src}")
        if i and (rate, n) != (hz, count):
            raise ValueError("AY stream lengths or rates differ")
        hz, count = rate, n
        pos = HEADER.size + extra
        for _ in range(3):
            pos = data.index(b"\0", pos) + 1
        if len(data) != pos + 16*n + 4 or not data.endswith(b"End!"):
            raise ValueError(f"invalid YM payload: {src}")
        regs = np.frombuffer(data, np.uint8, 16*n, pos).reshape((n, 16), order="F" if flags else "C")
        if (np.any(regs[:, 8:11] > 15) or np.any(regs[:, 1:6:2] > 15)
                or np.any(regs[:, 6] > 31) or (hz != 50 and np.any(regs[:, 7] != 63))):
            raise ValueError("unsupported AY registers")
        streams.append(regs)
    return hz, streams


def render_synth(streams: list[np.ndarray], hz: int = 50) -> np.ndarray:
    if hz not in SYNTH_RATES:
        raise ValueError(f"Unsupported synth rate: {hz} Hz")
    source = Path(__file__).resolve()
    core = source.parents[1] / "tools" / "v6emul" / "libs" / "v6core"
    if not core.is_dir():
        core = source.parents[2] / "v6emul" / "libs" / "v6core"
    if not core.is_dir():
        core = source.parents[3] / "tools" / "v6emul" / "libs" / "v6core"
    bridge = source.with_name("v6render.cpp")
    timer = core / "src" / "timer_i8253.cpp"
    headers = core / "include" / "core"
    inputs = [bridge, timer, headers / "sound_ay8910.h", headers / "timer_i8253.h"]
    turbo = "class TurboSound" in inputs[2].read_text(encoding="utf-8")
    library = bridge.with_suffix(".dll" if os.name == "nt" else ".so")
    if not library.exists() or any(p.stat().st_mtime > library.stat().st_mtime for p in inputs):
        with tempfile.TemporaryDirectory(dir=source.parent) as tmp:
            built = Path(tmp) / library.name
            subprocess.run(["g++", "-O3", "-std=c++17", "-shared", "-fPIC",
                            f"-DV6_TURBOSOUND={int(turbo)}", "-I",
                            str(core / "include"), str(bridge), str(timer), "-o", str(built)],
                           check=True)
            built.replace(library)
    run = ctypes.CDLL(str(library)).render_synth
    run.argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_int, ctypes.c_size_t, ctypes.c_int, ctypes.c_void_p]
    run.restype = None
    count = len(streams[0])
    if not 1 <= len(streams) <= 3 or any(
            (a.shape not in ((count,), (count, 2)) if i == 2 else a.shape != (count, 16))
            or a.dtype != (np.uint16 if i == 2 else np.uint8)
            for i, a in enumerate(streams)):
        raise ValueError("invalid synth register buffers")
    buffers = [np.ascontiguousarray(a) for a in streams]
    pointers = [a.ctypes.data for a in buffers] + [None] * (3 - len(buffers))
    pcm = np.empty(count * (RATE // hz), dtype=np.float32)
    pit_channels = 0 if len(streams) < 3 else streams[2].ndim
    run(*pointers, pit_channels, count, RATE // hz, pcm.ctypes.data)
    return pcm.astype(float)


def render(hz: int, streams: list[np.ndarray]) -> np.ndarray:
    if hz in SYNTH_RATES:
        mix = render_synth(streams, hz)
    else:
        mix = np.zeros(len(streams[0]))
        for i, regs in enumerate(streams):
            if i == 2:
                # Mode 0 goes high on the terminal tick, until the next reload.
                ticks = PIT_CLOCK // hz
                mix += (ticks + 1 - regs.astype(float)) / ticks
            else:
                mix += LEVEL[regs[:, 8:11]].sum(axis=1) / 10000
    mix -= mix.mean()
    peak = np.abs(mix).max()
    if peak < 1e-10:
        return np.zeros_like(mix)
    return mix * (0.94 / peak)
