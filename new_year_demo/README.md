# New Year demo

Boot `new_year.fdd` in drive A with TurboSound and one Barkar RAM disk
on port 10h. The scene appears while the song loads. Music
starts automatically and loops without further floppy reads.

To rebuild and launch Devector, set `DEVECTOR` to the full path to
`devector.exe` and run from the repository root:

```powershell
cd new_year_demo
make run
```

Use `mingw32-make run` if GNU Make is installed as `mingw32-make`.
`make` alone builds the floppy without launching the emulator.

The demo uses [the TurboSound toolchain](../v6turbosound/README.md)
plus Pillow for the splash and msgpack for verification. From the repository
root, with your Python environment activated:

```powershell
python -m pip install -r new_year_demo\requirements.txt
python new_year_demo\build.py
python new_year_demo\verify.py
```

The builder uses `splash_screen.png` and the full `ne bilo zemi.m4a` recording
from this folder at 50 Hz, independently of the main playlist.
The hardware scroll wraps upward every 256 rows. Snowflakes compensate for
the scroll to maintain their falling speed. The splash uses eight base
colors plus white. All eight palette entries with bit 3 set are white, so
flakes only touch the first plane at 8000h and restore its original highlights.
The builder samples four animation stages from `vfx_flare.png`. Up to three
ornaments sparkle at once, with independent random pauses. The glints scroll
with the trees and restore the snow underneath from a copy of the white plane
at 4000h.

The [8x8 Russian font](font.py) includes both cases and Ё/ё. The greeting
in [build.py](build.py) uses sixteen 12-character lines, including pauses.
One character cell appears per upward scroll step. Each line clears at the
top, and the greeting repeats every 256 steps. The second plane (A000h)
selects the existing gold color; the player saves and restores the cloud
bits beneath the strokes. White snow and flares still pass over the text.

Verification boots the image in v6emul, ejects it after loading, checks
playback through the loop and saves `build\preview.png` and `build\greeting.png`.
