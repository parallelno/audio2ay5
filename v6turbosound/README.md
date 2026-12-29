# TurboSound sunset for Vector-06C

**Boot `turbo.fdd` from the chosen build folder in drive A.** Leave B, C and D empty.
The ROM alone is not playable. The disk contains the program, graphics,
and complete ZX0 music files. Only the selected song loops.

## Play in Devector

From the audio2ay5 root, set `DEVECTOR` to the full path of TurboSound-capable
Devector (`4d90a85` or newer). Use GNU Make (`mingw32-make` on some Windows installs):

```powershell
make                # Default: 50 Hz
make run HZ=50      # Build and launch in Devector
make HZ=100         # Build a separate 100 Hz floppy
make run HZ=100
make run HZ=200     # 5 ms register updates; may fit fewer or shorter songs
make run HZ=250 STATIC=1
make run HZ=400 STATIC=1
```

`STATIC=1` removes the meter and waveform updates but keeps the scene,
track selection, titles and keyboard. Static outputs go to e.g.
`build\400hz-static`, separately from animated builds such as `build\200hz`.
Static mode is optional up to 200 Hz and required at 250 and 400 Hz.
These faster rates are experimental: shorter tracks fit in RAM, and
decoding time depends on the music. Verify your playlist with `test_disk.py`.

The Makefile prefers `.venv\Scripts\python.exe`, then `python` on PATH.
To launch an existing disk without rebuilding, use
`& $env:DEVECTOR -path (Resolve-Path .\v6turbosound\build\50hz\turbo.fdd).Path`.
`make fdd100hz` and `make run100hz` remain aliases for the 100 Hz targets.

Use floppy autoboot and a Barkar RAM disk on port 10h. Only songs using
more than four banks need a second disk on port 11h. Check the `RAM disks`
column in the selected rate's `tracks.csv`. In Emu80, press Alt+F8, enable **Turbo Sound
(2 AY)** and select one or two Barkar EDDs as needed.

Boot loads the scene, not music. At `SELECT TRACK`, press a digit. Switching songs
mutes both chips and shows `LOADING MUSIC` until the entire song is in
RAM. Playback, looping and restarting that song need no floppy access.
Reinsert the disk before selecting another song. A red halt signals a
disk read error or a high-rate decoder underrun.

| Key | Action |
|---|---|
| Left / Right | Previous / next track, wrapping at the ends |
| Space | Switch pages when there are more than ten songs, keeping the units digit if available |
| 0–9 | Start or restart the corresponding song on this page |

The title line shows the valid digits. Unassigned keys do nothing.
Holding a digit does not restart the song repeatedly.

## Experimental synthesis

`SYNTH=classic` is the default. The experimental modes require original
audio, not TS/M3U exports or the sampler. For example:

```powershell
make run HZ=200 SYNTH=fit
make run HZ=200 SYNTH=fit-pit
python v6turbosound\test_disk.py --hz 200 --synth fit-pit
```

`fit` uses two FFT windows and fits a weighted spectrum of square-wave
harmonics at legal AY periods and volume levels. It refines each voice,
adjusts levels to follow frame energy and retains close pitches across
frames. The model approximates magnitude, not oscillator phase. Listen
for changed dynamics and distortion before choosing it over `classic`.

`fit-pit` (50/100/200 Hz) selects a bass note for PIT1 (40–330 Hz)
and a second bass or melody for PIT2 (40–1200 Hz). It scores the pair
together, including idle choices, then fits the six AY voices to the
remaining spectrum. One AY voice can carry percussion. The timers favor
held pitches and have no volume control: expect more prominent notes,
possible distortion and shorter songs when the packed streams grow.
PIT0 still clocks playback. Output folders append `-fit` or `-fit-pit`
after the rate and optional `-static`, e.g. `build\200hz-fit-pit`.

## Build and check

From the repository root, with Python 3.11+, NumPy, sibling `v6gel`,
`v6asm` (including `v6fdd`), `v6clang` and Salvador. The build looks for
`..\arcade2\tools\local\zx0\salvador.exe`. If sibling binaries are missing,
set `SALVADOR`, `V6ASM`, `V6FDD`, `V6CLANG` or `V6EMUL` to the relevant
executable. `V6GEL` can point to the engine repository root.

```powershell
python v6turbosound\build.py --collection
python v6turbosound\test_disk.py --collection
python v6turbosound\test_disk.py --collection --video
python v6turbosound\build.py --collection --hz 100
python v6turbosound\test_disk.py --collection --hz 100
python v6turbosound\test_disk.py --collection --hz 200 --video
python v6turbosound\test_disk.py --hz 400 --static
```

`make`, `make run` and `--collection` use [fdd_tracks.txt](../fdd_tracks.txt).
List one path per line relative to the repository root, in key order starting
at 00. Blank lines and lines starting with `#` are ignored. For example,
`samples\long_real\00.m4a` is decoded by FFmpeg and synthesized at the
selected rate. Each disk uses one rate for all tracks. Only 50 Hz accepts
`.ts` and `.m3u` exports in classic mode, including a matching `results\turbo` export
when the original audio is missing. Each M3U joins its parts into one song.

The converter uses CuPy for FFTs when CUDA is available, otherwise NumPy.
Up to 22 Salvador processes (26 with `fit-pit`) compress registers in parallel. `build\cache`
stores conversion and compression results separately for each rate. Changing
audio or converter code invalidates conversion; changing registers, Salvador
or packer code invalidates compression. Remove `build\cache` for a fresh build.

Select 1–17 songs. The duration limit depends on compression, not a fixed
frame count. Only songs that exceed the packed RAM layout are shortened.
If a song cannot fit the remaining floppy space, the builder reports it,
skips it and considers later entries. Source audio and exports are unchanged.
See the selected rate's `tracks.csv` for original and retained frames, ZX0 size, RAM usage
and disk allocation.

Each build replaces only the selected rate's disk. At 50 Hz, omit `--collection`
from both commands to use the two tracked songs. `--sampler` uses ten
11-second excerpts at 50 Hz. At higher rates the default is the shared playlist.
Alternatively, pass 1–17 paths to the builder and test
in playlist order. Only the exporter's fixed-volume dual-AY subset is
supported.

The tests need `msgpack`, `Pillow` and sibling `v6emul` at `39a589e` or
newer with `res\boot\boots.bin`. They boot A alone, switch songs by keyboard
and check both AYs. They compare the packed RAM banks with the floppy files,
compare every decoded frame, sample actual AY port writes via an instruction
trace, verify PIT timing, check floppy read counts and eject A to test
looping and restarting. Without `--video`, every song plays through its end.
Video mode captures ten playing seconds per song, skipping loading pauses,
to `turbo.mp4` beside the selected floppy using FFmpeg
with libx264 and the project's `g++` bridge. Audio is rendered from the player's
decoded register pages at the selected rate, not from source recordings.

## Packed player

The [packer](packed.py), [loader](loader.asm) and [player](player.asm)
serve all rates. Each of the 22 register streams (R0–R10 per chip) is compressed
independently with classic ZX0 and must fit one 32 KiB window. The entire
song stays packed across up to eight windows. v6gel's Gigachad16 tasks
decode 16 values at a time into one circular 256-byte page per stream in main RAM.
`fit-pit` adds four streams for the [timer divisors](../docs/format.md#experimental-floppy-frames).
The raw files in `build` are for host-side comparison only.

PIT channel 0 divides 1.5 MHz by the selected update rate. Above 200 Hz
the player primes six 16-frame batches, then queues another 22 tasks
every 16 ticks. It polls the PIT between tasks and defers work near
the next update. [main.asm](main.asm) scans keys during the display interrupt.
Meters use the decoded volumes and redraw only changed segments. A graphics
pass has six meter updates and eight four-column wave updates. Each music
tick runs at most 14 slices at 50 Hz or four at higher rates, yielding
early when the PIT count is low. The builder verifies sector placement; don't rearrange
files on the floppy.
