# 100 Hz TurboSound for Vector-06C

From the repository root:

```powershell
make fdd100hz
make run100hz
python v6turbosound100hz\test_disk.py
python v6turbosound100hz\test_disk.py --video
```

`make run100hz` builds and opens `build\turbo.fdd` in the TurboSound
Devector executable specified by `DEVECTOR`. Use floppy autoboot on A,
with a Barkar RAM disk on port 10h. Only songs using more than four banks
need a second disk on port 11h. Check the `RAM disks` column in
`build\tracks.csv`. In Emu80, press Alt+F8, enable **Turbo Sound (2 AY)**
and select one or two Barkar EDDs as needed.

The original `make` and `make run`
still build the [50 Hz demo](../v6turbosound/README.md). Use the same
toolchain, plus FFmpeg to decode source audio. The new build uses the
sibling v6gel Gigachad16 player and Salvador's classic ZX0 mode.

## Playlist and controls

Edit [fdd_tracks100hz.txt](../fdd_tracks100hz.txt). List original audio
files, one path per line relative to the repository root. Blank lines and
lines beginning with `#` are ignored. Do not supply 50 Hz TS exports.
The builder analyses audio at 10 ms intervals. For a one-off build:

```powershell
python v6turbosound100hz\build.py samples\long_real\02.m4a
```

The builder uses CuPy for batched FFTs when CUDA is available, otherwise
NumPy. Voice assignment runs on the CPU. Up to 22 Salvador processes pack
the register streams in parallel. The build reports stage times and caches
converted audio and ZX0 streams separately in `build\cache`. Reordering
tracks reuses both stages. Changing the audio or converter invalidates the
conversion; changing register data, Salvador or packing code invalidates
compression. Remove `build\cache` to force a fresh build.

The builder considers songs in order. If a song exceeds the RAM layout,
it estimates a shorter prefix from the compressed bank sizes and verifies
the fit by recompressing, narrowing the search to one frame. If it
doesn't fit the remaining floppy space, it is skipped and later songs
are still considered. The selector supports up to 17 songs. Check
`build\tracks.csv` for IDs, original and retained frame counts, compressed
sizes, RAM use (1 KiB sectors) and disk allocation (2 KiB clusters).

Boot is silent. Press **0–9** to select a song, **Space** to change pages,
or **Left/Right** to step between songs. Changing the song mutes both
chips, loads the entire packed song, then starts playback. The current
song repeats or restarts without accessing the floppy. A red halt means
a read error.

## Player

The builder imports the task setup, scheduler, resumable ZX0 decoder and
AY output macro from v6gel's `engine\sound\v6_gc.asm` (svofski, ZX0 port
by ivagor). It keeps interrupts disabled during task setup and changes
end-of-stream handling to rewind each register independently without
resetting its circular write position. Generated assembly is in `build`.

Each chip has 11 register streams (R0–R10). The streams stay compressed
in eight 32 KiB windows across two RAM disks. Each stream must fit one
window because GC reads via ordinary memory instructions. The player
keeps 22 circular pages of 256 bytes in main RAM. Salvador's `-w 256`
limits backward references to that history. Each task produces 16 values;
the scheduler runs 22 tasks per 16 ticks after priming all pages.

The i8253 channel 0 runs in mode 2 with divisor 15,000 at 1.5 MHz. The
foreground polls latched counts for reloads; this is **not** a PIT interrupt.
The display interrupt scans the keyboard. The PIT is a clock, not a bass
voice. Audio writes do not depend on floppy transfer speed or video rate.

The v6emul test checks all 22 register readbacks against the converted
100 Hz frames, measures CPU cycles per tick, checks floppy read counts
and ejects A during the last song. `--video` records ten playing seconds
per song to `build\turbo.mp4`, rendering both AY readbacks at 100 Hz.
The raw comparison files are host-only and are not placed on the floppy.
