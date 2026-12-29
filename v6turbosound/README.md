# TurboSound sunset for Vector-06C

**Boot only `build\turbo.fdd` in drive A.** Leave B, C and D empty.
The ROM alone is not playable. The disk contains the program, graphics,
and complete ZX0 music files. Only the selected song loops.

## Play in Devector

From the audio2ay5 root, set `DEVECTOR` to the full path of TurboSound-capable
Devector (`4d90a85` or newer). Use GNU Make (`mingw32-make` on some Windows installs):

```powershell
make       # Build the floppy from fdd_tracks.txt
make run   # Build and launch it in Devector
```

The Makefile prefers `.venv\Scripts\python.exe`, then `python` on PATH.
To launch an existing disk without rebuilding, use
`& $env:DEVECTOR -path (Resolve-Path .\v6turbosound\build\turbo.fdd).Path`.

Use floppy autoboot and a Barkar RAM disk on port 10h. Only songs using
more than four banks need a second disk on port 11h. Check the `RAM disks`
column in `build\tracks.csv`. In Emu80, press Alt+F8, enable **Turbo Sound
(2 AY)** and select one or two Barkar EDDs as needed.

Boot loads the
scene, not music. At `50 HZ SELECT TRACK`, press a digit. Switching songs
mutes both chips and shows `LOADING MUSIC` until the entire song is in
RAM. Playback, looping and restarting that song need no floppy access.
Reinsert the disk before selecting another song. A red halt signals a
disk read error.

| Key | Action |
|---|---|
| Left / Right | Previous / next track, wrapping at the ends |
| Space | Switch pages when there are more than ten songs, keeping the units digit if available |
| 0–9 | Start or restart the corresponding song on this page |

The title line shows the valid digits. Unassigned keys do nothing.
Holding a digit does not restart the song repeatedly.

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
```

`make`, `make run` and `--collection` use [fdd_tracks.txt](../fdd_tracks.txt).
List one path per line relative to the repository root, in key order starting
at 00. Blank lines and lines starting with `#` are ignored. For example,
`samples\long_real\00.m4a` selects `results\turbo\long_real\00.m3u` or,
if no playlist exists, `results\turbo\long_real\00.ts`. The build reuses
existing exports and runs the batch converter for missing ones. To refresh
changed audio, run `convert_turbo.bat` on it. Direct `.ts` and `.m3u` paths
also work. Each M3U joins its parts into one song.

The shared packer compresses up to 22 registers in parallel and reuses
ZX0 streams in `build\cache` when the register data, Salvador and packing
code are unchanged. Removing that directory forces recompression, not
reconversion of existing exports.

Select 1–17 songs. The duration limit depends on compression, not a fixed
frame count. Only songs that exceed the packed RAM layout are shortened.
If a song cannot fit the remaining floppy space, the builder reports it,
skips it and considers later entries. Source audio and exports are unchanged.
See `build\tracks.csv` for original and retained frames, ZX0 size, RAM usage
and disk allocation.

All builds replace the same disk. Omit `--collection` from both commands
to use the two tracked songs. `--sampler` uses ten 11-second excerpts.
Alternatively, pass 1–17 audio2ay5 `.ts` or `.m3u` paths to the builder
in playlist order. Only the exporter's fixed-volume dual-AY subset is
supported.

The tests need `msgpack`, `Pillow` and sibling `v6emul` at `39a589e` or
newer with `res\boot\boots.bin`. They boot A alone, switch songs by keyboard
and check both AYs. They compare the packed RAM banks with the floppy files,
verify register readbacks and PIT timing, check floppy read counts and eject A to test
looping and restarting. Without `--video`, every song plays through its end.
Video mode captures ten playing seconds per song, skipping loading pauses,
to `build\turbo.mp4` using FFmpeg
with libx264 and the project's `g++` bridge. Audio is rendered from chip
readback at 50 Hz, not from source recordings or the host sound device.

## Packed player

The [packer](../v6turbosound100hz/packed.py), [loader](../v6turbosound100hz/loader.asm)
and [player](../v6turbosound100hz/player.asm) are shared with the 100 Hz
version. Each of the 22 register streams (R0–R10 per chip) is compressed
independently with classic ZX0 and must fit one 32 KiB window. The entire
song stays packed across up to eight windows. v6gel's Gigachad16 tasks
decode 16 values at a time into 22 circular 256-byte pages in main RAM.
The raw files in `build` are for host-side comparison only.

The 50 Hz build uses the original TS frames without resampling. PIT channel
0 divides 1.5 MHz by 30,000 for one update every 20 ms. [main.asm](main.asm)
scans keys during the display interrupt and updates all six meters and the
wave each music tick. The builder verifies sector placement; don't rearrange
files on the floppy.
