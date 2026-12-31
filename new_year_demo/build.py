"""Build the self-starting New Year TurboSound floppy."""
from pathlib import Path
from random import Random
import sys

import numpy as np
from PIL import Image
from font import GLYPHS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from v6turbosound.build import read_tracks
from v6turbosound.packed import build_disk

BUILD = HERE / "build"
TRACK = HERE / "ne bilo zemi.m4a"
HZ = 50
LINES = (
    "Поздравляю", "всех с", "наступающим!", "",
    "Желаю", "нестареющей", "памяти,", "высокого",
    "потенциала", "и чтобы ядра", "всегда", "работали",
    "на высокой", "частоте!", "", "",
)
BALLS = [(10, 39), (39, 28), (48, 71), (7, 100), (37, 131), (9, 137),
         (7, 175), (35, 198), (5, 228), (31, 246), (224, 28), (253, 42),
         (250, 84), (225, 100), (247, 109), (220, 134), (250, 160),
         (225, 175), (228, 200), (250, 192), (243, 244)]


def flare_masks():
    with Image.open(HERE / "vfx_flare.png") as sheet:
        if sheet.size != (1536, 1024):
            raise ValueError("Expected the 1536x1024 four-stage flare sheet")
        black = Image.new("L", sheet.size)
        black.paste(sheet.convert("L"), mask=sheet.getchannel("A"))
    for x, y in [(386, 264), (1155, 264), (386, 742), (1155, 740)]:
        tile = black.crop((x-255, y-165, x+256, y+166))
        light = np.array(tile.resize((39, 25), Image.Resampling.BOX))
        # Keep the thin rays, but suppress the diffuse halo on a one-bit plane.
        yy, xx = np.ogrid[-12:13, -19:20]
        yield light >= np.where((xx == 0) | (yy == 0), 12, 65)


def flare_data():
    masks = list(flare_masks())
    lines = [f"BALL_COUNT = {len(BALLS)}", "balls:"]
    for i in range(len(BALLS)):
        lines.append("    .word " + ",".join(f"glint_{i}_{j}" for j in range(4)))
    for i, (x, y) in enumerate(BALLS):
        for j, mask in enumerate(masks):
            # Sparse byte masks in unscrolled VRAM coordinates, clipped at the edges.
            rows = {}
            for dy, dx in zip(*np.nonzero(mask)):
                px, py = x + int(dx) - 19, y + int(dy) - 12
                if 0 <= px < 256 and 0 <= py < 256:
                    addr = 0x8000 + (px//8)*256 + 255-py
                    rows[addr] = rows.get(addr, 0) | (128 >> (px % 8))
            data = [b for addr, bits in rows.items() for b in (addr >> 8, addr & 255, bits)]
            lines.append(f"glint_{i}_{j}: .byte " + ",".join(map(str, [*data, 0])))
    return lines


def greeting(pixels):
    # One 16-pixel band per line; the first line starts near the bottom.
    if len(LINES) != 16 or any(len(line) > 12 for line in LINES):
        raise ValueError("Greeting must fit 16 lines of 12 cells")
    lines = ["font:"]
    for glyph in GLYPHS.values():
        lines.append("    .byte " + ",".join(map(str, reversed(bytes.fromhex(glyph)))))
    lines.append("greeting:")
    for i, line in enumerate(LINES):
        row = (240 + 16*i) % 256
        for col, ch in enumerate(line.center(12)):
            x = 80 + col*8
            if ch != " " and pixels[row:row+8, x:x+8].max() > 1:
                raise ValueError(f"Greeting overlaps a branch at {x}, {row}")
        lines.append("    .byte " + ",".join(str(list(GLYPHS).index(c)) for c in line.center(12)))
    return lines


def scenery():
    with Image.open(HERE / "splash_screen.png") as image:
        if image.mode != "P" or image.size != (256, 256) or image.getextrema()[1] > 15:
            raise ValueError("Expected a 256x256 indexed splash with up to 16 colors")
        rgb = np.array(image.getpalette()[:48]).reshape(16, 3)
        pixels = np.array(image)
    # Dark sky, cloud, ice, fir shadows, gold, two greens and red (RGB332).
    # Bit 3 is the first physical plane at 8000h. It overrides any base color.
    base = np.array([(0, 1, 2), (0, 2, 3), (3, 5, 3), (0, 1, 1),
                     (6, 5, 0), (0, 3, 0), (1, 5, 0), (6, 1, 0)])
    palette = np.vstack((base * 255 / [7, 7, 3], [255, 255, 255]))
    distance = ((rgb[:, None] - palette)**2).sum(axis=2)
    pixels = distance.argmin(axis=1)[pixels]
    colors = [*(base @ [1, 8, 64]), *([255]*8)]
    planes = np.packbits(pixels[::-1, :, None] & [8, 4, 2, 1], axis=1).T
    lines = ["colors: .byte " + ",".join(map(str, colors)), "flakes:"]
    rng = Random(2027)
    for col in range(32):
        # Two flakes in one strip share a speed and stay half a screen apart.
        y = rng.randrange(256)
        speed = rng.randrange(120, 241)
        for row in (y, y ^ 128):
            saved = planes[0, col, [(row+i) % 256 for i in range(3)]]
            record = [128+col, row, 0, speed, rng.randrange(32), *saved]
            lines.append("    .byte " + ",".join(map(str, record)))
    lines.append("flakes_end:")
    lines.extend(flare_data())
    lines.extend(greeting(pixels))
    (BUILD / "snow.asm").write_text("\n".join(lines) + "\n")
    return planes.tobytes()


if __name__ == "__main__":
    BUILD.mkdir(exist_ok=True)
    build_disk(read_tracks([TRACK], HZ), BUILD, HZ,
               standalone_main=HERE / "main.asm", artwork=scenery())
    image = HERE / "new_year.fdd"
    image.write_bytes((BUILD / "turbo.fdd").read_bytes())
    print(image)
