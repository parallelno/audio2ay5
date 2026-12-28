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

Use floppy autoboot and one 256 KiB RAM disk on port 11h. Boot loads the
scene, not music. At `SELECT TRACK 0-9`, press a digit. Switching songs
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

Select 1–17 songs, each at most 225.28 seconds, with at most 761,856 bytes
of allocated music on disk. See `build\tracks.csv` for per-track sizes.

All builds replace the same disk. Omit `--collection` from both commands
to use the two tracked songs. `--sampler` uses ten 11-second excerpts.
Alternatively, pass 1–17 audio2ay5 `.ts` or `.m3u` paths to the builder
in playlist order. Only the exporter's fixed-volume dual-AY subset is
supported. Oversized playlists fail rather than spilling onto another disk.

The tests need `msgpack`, `Pillow` and sibling `v6emul` at `39a589e` or
newer with `res\boot\boots.bin`. They boot A alone, switch songs by keyboard
and check both AYs. They compare every decoded block with the source at
the first playing frame, check floppy read counts and eject A to test
looping and restarting. Without `--video`, every song plays through its end.
Video mode captures ten playing seconds per song, skipping loading pauses,
to `build\turbo.mp4` using FFmpeg
with libx264 and the project's `g++` bridge. Audio is rendered from chip
readback at 50 Hz, not from source recordings or the host sound device.

## Packed player

Every 256 frames form 22 register pages (R0–R10 on each chip). Each
5,632-byte block is independently compressed with Salvador `-classic`.
The final block is zero-padded before compression; the player stops at
the exact frame count. Packed blocks share sectors. The builder verifies
their physical layout, so don't rearrange files on the floppy.

[loader.asm](loader.asm) reads the selected song one block at a time into
main RAM at 5000h. v6gel's `dzx0` expands each block at 6400h before it
is copied into the RAM disk. Four banks hold 11 blocks each, limiting a
song to 11,264 frames (225.28 seconds). Only after the last copy does
playback start. [player.asm](player.asm) uses stack mapping and the high
address byte to select a register page and the low byte to select the
frame. No transposition or decompression runs in the interrupt.
[main.asm](main.asm) scans keys, reads back the six volumes and animates
the meters and wave. This has been tested in emulation, not on physical
floppy hardware.
