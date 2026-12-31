"""Check the self-starting disk against the original song and scene in v6emul."""
import numpy as np
from PIL import Image

from build import BALLS, BUILD, HERE, HZ, LINES, TRACK, flare_masks, read_tracks
from font import GLYPHS
from v6turbosound.check_disk import boot, check_ay_writes, run_disk


def check_text(scene, live, steps):
    expected = scene.reshape(4, 32, 256).copy()
    for line, text in enumerate(LINES):
        age = (steps - 16*line) % 256
        if steps < 16*line or age >= 240:
            continue
        row = (8 - 16*line) % 256
        for col, ch in enumerate(text.center(12)[:age], 10):
            stroke = np.frombuffer(bytes.fromhex(GLYPHS[ch]), np.uint8)[::-1]
            expected[1, col, row:row+8] |= stroke
            expected[3, col, row:row+8] &= ~stroke
    np.testing.assert_array_equal(live[8192:], expected[1:].flatten())


def verify(sock, stream, output, hz):
    request, run, memory, symbols, value, reads = boot(sock, stream, output)
    for _ in range(3500):
        run(1)
        if value("ts_track"):
            break
    else:
        raise AssertionError("Autoplay stalled")
    request(98, driveIdx=0)
    loaded = reads()
    _, song = next(read_tracks([TRACK], hz))
    assert song == (output / "T00.raw").read_bytes()
    scene = np.frombuffer((output / "SCENE.BIN").read_bytes(), np.uint8)
    elapsed = seen = 0
    period = 3000000//hz
    late_check = len(song)//22 - 2*hz
    masks = list(flare_masks())
    overlays = {}
    for index, (x, y) in enumerate(BALLS):
        for stage, mask in enumerate(masks):
            canvas = Image.new("1", (256, 256))
            canvas.paste(Image.fromarray(mask), (x-19, y-12))
            overlays[index + 64*stage] = np.packbits(np.array(canvas)[::-1], axis=1).T.flatten()
    stages = set()
    targets = set()
    peak = 0
    captured = False
    steps = 0
    checked = set()
    checkpoints = {6, 229, 244, 267, 370}
    start = value("ticks", 2)
    while seen < len(song)//22 + 32:
        near_check = any(0 <= n-steps <= 2 for n in checkpoints - checked)
        elapsed += run(1 if not captured or near_check else 12)["cc"]
        current = value("ticks", 2)
        previous = steps
        steps += (255 - value("scroll") - steps) % 256
        if previous == steps and steps in checkpoints - checked:
            check_text(scene, np.frombuffer(memory(0x8000, 32768), np.uint8), steps)
            checked.add(steps)
            if steps == 229:
                raw = request(-3)
                img = Image.frombytes("RGBA", (raw["width"], raw["height"]), raw["pixels"])
                img.resize((256, 256), Image.Resampling.NEAREST).save(output / "greeting.png")
        assert abs((current-start)*period - elapsed) < period+500, (seen, current, elapsed)
        slots = memory(symbols["flares"], 12)
        active = [n for n in slots[1::4] if n != 255]
        assert len({n % 64 for n in active}) == len(active) <= 3
        peak = max(peak, len(active))
        targets.update(n % 64 for n in active)
        stages.update(n // 64 for n in active)
        if not captured and len(active) == 3 and sum(n//64 in (1, 2) for n in active) >= 2:
            # Video frame boundaries can fall inside a redraw. Capture a
            # completed composite with three visible glints, not just timers.
            expected = np.frombuffer(memory(0x4000, 8192), np.uint8).copy()
            for n in active:
                expected |= overlays[n]
            if expected.tobytes() == memory(0x8000, 8192):
                raw = request(-3)
                img = Image.frombytes("RGBA", (raw["width"], raw["height"]), raw["pixels"])
                img.resize((256, 256), Image.Resampling.NEAREST).save(output / "preview.png")
                captured = True
        pages = memory(0x6000, 22*256)
        for tick in range(seen, current):
            pos = tick*22 % len(song)
            assert pages[tick % 256::256] == song[pos:pos+22], tick
        if seen < 2*hz <= current or seen < late_check <= current:
            live = np.frombuffer(memory(0x8000, 32768), np.uint8)
            assert not (scene[:8192] & ~live[:8192]).any(), "snow damaged scenery"
            snow = np.frombuffer(memory(0x4000, 8192), np.uint8)
            changes = np.unpackbits(scene[:8192] ^ snow).sum()
            scroll = request(27)["scrollVert"]
            print(current, changes, scroll, flush=True)
            assert 100 < changes <= 64*5
            if seen < 2*hz:
                assert 240 < scroll < 255, "expected upward hardware scroll"
        seen = current
    assert checked == checkpoints, checked
    assert captured and peak == 3 and len(targets) > 3 and stages == set(range(len(masks)))
    print(f"Flare targets: {len(targets)}, peak simultaneous: {peak}")
    check_ay_writes(request, symbols["ts_tick"], song)
    assert reads() == loaded
    print(f"{seen} ticks, {(seen-start)*3000000/elapsed:.3f} Hz")


if __name__ == "__main__":
    assert (HERE / "new_year.fdd").read_bytes() == (BUILD / "turbo.fdd").read_bytes()
    run_disk(BUILD, HZ, False, checker=verify)
