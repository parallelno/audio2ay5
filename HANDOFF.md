# audio2ay5: handoff for the standalone project

## Start here

The goal is recognizable, full-length real music and chiptunes on Vector-06C
sound hardware. **The user's preferred result is 50 Hz synth, two AY chips,
native Turbo Sound in Ay_Emul.** The user listened to the first TS export
and described it as "increadible good!" Preserve this as the listening
baseline. Do not replace it with a PCM recording, a single chip, or a
different arrangement just because an objective score is higher.

The previous project was cloned from 
<https://github.com/parallelno/audio2ay3.git> at `7dd8163` into the sibling
`audio2ay3` folder. It is a reference and regression dependency, not a
runtime dependency of the batch converter.

## Recreate the environment after moving

1. Preserve `source` including the C++ bridge, `docs`, both requirements
   files, `convert_turbo.bat`, README, this document and `.gitignore`.
   Back up `samples`, `results`, `demos` and `tools` separately. Audio,
   generated registers and `results/turbo` are ignored in whole or part.
   Check rights before redistributing songs, third-party tools or codecs.
2. `tools\v6emul` is itself a Git checkout, observed at `4feecaa`. Plan
   for a submodule or a separately restored dependency, not an accidental
   nested repository. The bridge needs `libs\v6core\include\core\sound_ay8910.h`,
   `libs\v6core\include\core\timer_i8253.h` and `libs\v6core\src\timer_i8253.cpp`
   under that checkout. These three files matched the original parent
   repository copies by SHA-256. Preserve licensing and attribution.
   [chips.py](source/chips.py) prefers this project-local copy, then tries
   sibling `..\v6emul` and finally the old repository location.
3. Do **not** relocate `.venv`, `__pycache__`, `source\v6render.dll` or
   `source\v6render.so`. Recreate the venv and rebuild the bridge from
   source. Have 64-bit `g++` with C++17 support, `ffmpeg` with libmp3lame,
   `ffprobe` and optionally `ffplay` on PATH. The original `g++` was the
   parent repository's LLVM-MinGW clang 23.1.8 driver; moving the folder
   will not install it. The bridge builds automatically on first synth
   render or a newer source/header timestamp. The source directory must
   be writable. Close Python processes holding the DLL before rebuilding.
4. Tested on Windows with Python 3.12.10, NumPy 2.5.5, CuPy 14.3.0,
   FFmpeg 8.1.1 and an RTX 4090. From the new root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-gpu.txt
.\.venv\Scripts\python.exe -m pip check
.\convert_turbo.bat "samples\long_chiptunes\01.m4a"
```

For CPU only use `requirements.txt` instead and pass `--device cpu`.
No GPU, model downloads, neural runtimes or stems are required.
The BAT prefers the local venv and otherwise invokes `python` on PATH.
Migration smoke test: a fresh temporary root with spaces in its name,
only the BAT, Python sources, C++ bridge, three v6core inputs above and
chiptune 01, no cached DLL or sibling repositories, rebuilt and produced
byte-identical TS and MP3 via `convert_turbo.bat --device cpu samples\long_chiptunes`.

## Daily conversion and playback

```powershell
.\convert_turbo.bat
.\convert_turbo.bat "samples\long_suno\PixelQuest(1).mp3"
.\convert_turbo.bat --device cpu "samples\long_real"
.\convert_turbo.bat "D:\Music\song one.flac" "D:\Music\song two.wav"
```

Double-click for the three default folders, or drag files/folders onto
the BAT. The launcher passes its arguments to [batch_turbo.py](source/batch_turbo.py).
It runs a single Python process, reuses the CUDA context, scans the top level
of each folder and processes songs individually. Folder extensions: MP3,
M4A, AAC, WAV, FLAC, OGG, Opus, WMA. Explicit files go through FFmpeg.
Outputs go to `results\turbo\<immediate parent folder>\<song stem>.*`.
Use distinct folder names and stems. Matching outputs are replaced; do not
use an output directory as input. If replacing a song with a different
length, check for obsolete numbered parts or playlists from earlier runs.
The batch reports per-track failures and returns a nonzero exit code.

* In `tools\Ay_Emul29b32W64\Ay_Emul.exe` (tested user build 2.9.32.7),
  open the **`.ts`**, not the main `.ym`. TS means Turbo Sound, not
  MPEG video. Select AY-3-8910, 1.75 MHz, 50 Hz, mono for the closest
  comparison. Stereo pans voices; it does not enable a second chip.
* For multipart songs open the **`.m3u`**; keep its adjacent `.part01.ts`,
  `.part02.ts`, etc. in order. Disable single-song repeat. Part boundaries
  may reset oscillator phase or produce a gap in an external player. The
  files contain all frames, with no crossfades, duplicated or omitted rows.
  The MP3 is one uninterrupted render of the same two register streams.
  Playlist ordering was verified, not gapless GUI playback.
* Native TS does not implement the Vector i8253. For timer arrangements
  play a `dual-pit` WAV or MP3 instead. This is prerecorded output of the
  chip model. Omitting the PIT from a timer arrangement can lose bass.
  Batch mode deliberately synthesizes `dual` from scratch, not `dual-pit`
  with the timer discarded.

For individual steps use [audio2ay.py](source/audio2ay.py). Unlike the BAT,
the basic `convert` CLI defaults to **dac, ay**. Be explicit:

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py source\audio2ay.py convert samples\long_chiptunes\01.m4a pair.ym --profile synth --mode dual
& $py source\audio2ay.py turbo pair.ym pair.ts
& $py source\audio2ay.py render pair.ym pair.mp3 --mode dual
& $py source\audio2ay.py play pair.ym --mode dual
& $py source\audio2ay.py convert samples\long_real\01.m4a bass.ym --profile synth --mode dual-pit
& $py source\audio2ay.py render bass.ym bass.wav --mode dual-pit
```

`turbo` alone produces a single TS and rejects oversized input. Use the
BAT for automatic segmentation. `--seconds` limits analysis for quick
checks. Full conversion buffers a song in memory; runtime and RAM usage
grow with duration. Use full music for decisions, not just test tones.

## How conversion works

* audio2ay3 used neural source separation and pitch transcription followed
  by note prioritization. Dropping notes to fit three or six channels can
  lose timbre, attacks and percussion. v4 works on audio directly. FFmpeg
  downmixes/resamples to mono; DC is removed and peaks normalized.
* [encode.py](source/encode.py), synth: 50,000 samples/s input, 1,000 samples
  per frame. Overlapping 4,096-point Hann windows, 8,192-point real FFT,
  interpolated spectral maxima, greedy square-wave fitting with odd harmonic
  suppression, nearby-pitch voice assignment, short-window RMS dynamics and
  broadband noise detection. R0-R5 set periods, R6 noise period, R7 mixer,
  R8-R10 fixed volumes. AY clock / (16 x period) gives tone frequency.
  A high-energy bass component can use i8253 counter 0 in mode 3 at 1.5 MHz.
  Reload 2 is ultrasonic idle. On chiptune 01 the PIT was active in only
  91/1,648 frames. The other two counters are not used.
* `ay`, `dual`, `dual-pit` select one AY, two AYs, or two plus one timer
  counter. Uncompressed YM6 files contain one chip each, 16 bytes/frame,
  R13=255 to avoid envelope restarts. `name.ym` = AY1, `name.ay2.ym` =
  AY2, `name.pit` = PIT4 + little-endian uint16 rate, uint32 count, uint16
  reloads. The loader targets v4's subset, not all existing YM songs.
* [turbosound.py](source/turbosound.py) converts paired 50 Hz streams into two
  PT3 v3.6 modules. Rows select sample banks, volume, noise and effect 3
  sample positions. A line holds mixer flags, amplitude and an exact period
  offset from C-1 (0xC22). No pitch snapping to notes. The trailer is
  `PT3!`, little-endian uint16 size A, `PT3!`, size B, `02TS`. See Sergey
  Bulba's [official sources](https://bulba.untergrund.net/progr_e.htm),
  Ay_Emul 2.9 `Players.pas`, and the bundled `readme.beta.txt` around line
  607. The player accepts tracker pairs, not two concatenated YM dumps.
* Exporter limits per chip: 85 patterns x 64 rows = 5,440 frames (108.8 s),
  65,535 bytes and 31 banks x 128 distinct sample lines. The byte limit
  often binds earlier. `song_parts` increases the number of equal-duration
  sections until both chips fit at identical boundaries. No downsampling or
  reduced polyphony to meet a file-size limit.

## Preview investigation and trust boundary

The user compared `01_synth_dual.ym` to `01_synth_dual.mp3` and observed
the MP3 was much richer. Both original combined MP3s (dual and dual-PIT)
could be regenerated byte-for-byte from isolated register inputs. They
did not use the source recording. However, the original Python preview
used idealized oscillators and per-voice centering. It was replaced with
[v6render.cpp](source/v6render.cpp), a ctypes bridge to `AYWrapper` and
`TimerI8253`. It preserves counter and noise state, clocks 30,000 PIT ticks
per frame and averages 30 ticks per output sample. This intentionally
differs from v6emul's `> 30` buffer threshold. It assumes simultaneous
frame writes, two equal-gain AY instances and no analog filtering. Only
whole-track DC removal and normalization precede FFmpeg encoding. This is
not a recording of the external player or a bus-cycle-accurate machine.

Two supplied screen recordings were aligned by audio, not screen time.
During song seconds 1-10, external YM playback matched AY1 at 0.994
spectral cosine versus 0.885 for the mix. MP3 playback matched the mix
at 0.985 versus 0.881 for AY1. The MP3 capture was ~14.5 dB louder after
mono downmix. AY1 enabled noise in 0/450 frames, AY2 in 311. The missing
chip accounted for much of the percussion. `.ay1.mp3` and `.ay2.mp3`
beside the original 01 benchmark mixes isolate the chips. All six new
chiptune synth previews reproduced byte-for-byte from register-only inputs.
The user subsequently confirmed the native TS result by listening.

## Measurements and tests

`results\benchmark.csv` holds the earlier 18 runs (two full 01 tracks x
three profiles x three devices/configurations of AY/PIT). Scores below
use the corrected renderer. Similarity is cosine of flattened square-root
FFT magnitudes over the common duration, nonoverlapping 2,048-sample
Hann windows at 50 kHz after MP3 decoding. This is not percent fidelity,
phase accuracy or a substitute for listening. v3 is its supplied
`results\demucs-ft_dual` reference, not a fresh neural conversion.

| Dual AY, no PIT | v3 | v4 synth | stream | DAC |
|---|---:|---:|---:|---:|
| Real 01, 60.672 s | .660 | .783 | .931 | .999 |
| Chiptune 01, 32.960 s | .721 | .823 | .826 | .998 |
| Real 00, first 12 s | .609 | .704 | not measured | .9998 |
| Chiptune 00, first 12 s | .661 | .811 | not measured | .9976 |

Only synth is a same-rate comparison. Earlier idealized 01 synth scores
of .834/.865 are obsolete. Chiptune dual-PIT changed from .864 to .827.
With `--device auto` CuPy accelerates batched FFTs or DAC table lookups.
`--device gpu` requires CUDA; auto warns and uses CPU if unavailable.
CPU and RTX 4090 registers matched in all 18 runs. For dual-PIT DAC,
warm median encode of three runs: real 228 vs 51 ms (4.49x), chiptune
144 vs 44 ms (3.26x). Fresh CPU/GPU CLI including decode and writes but
not MP3: real .662/.892 s, chiptune .472/.755 s. Startup made a single
GPU invocation slower. Batch avoids reinitializing CUDA for each track.

```powershell
.\.venv\Scripts\python.exe source\test_audio.py -v
.\.venv\Scripts\python.exe source\benchmark.py
```

Six tests passed. Coverage includes 45 short round trips across five
fixtures (arpeggio, bass/lead, drums, chords, trumpet), malformed timer,
silence, DC steps, chip additivity, v3 comparisons, TS decode, rejection
of high-rate TS and a split across 5,441 frames. The full suite expects
`..\audio2ay3\samples\short`, reference inputs and MP3s. The benchmark
needs GPU requirements plus the sibling v3 MP3s and overwrites earlier
benchmark outputs. After separation, either keep that sibling or explicitly
relocate those test fixtures and update the paths. The batch has no such
dependency. A standalone check is `python source\test_audio.py AudioTests.test_long_turbo_sound`.

### Complete batch audit

| Input group | Songs / MP3s | TS files | M3U playlists |
|---|---:|---:|---:|
| long_suno | 9 | 17 | 7 |
| long_real | 6 | 15 | 4 |
| long_chiptunes | 5 | 6 | 1 |
| Total | 20 | 38 | 12 |

Eight songs fit one TS each. The longest, real 05, used five parts.
The batch ran on RTX 4090, then `PixelQuest(1).mp3` was also rerun via
the BAT on CPU with a quoted relative path. A separate full audit read
each M3U in order, checked the footer and chip lengths, decoded PT3 with
`unpack_pt3` (now in [turbosound.py](source/turbosound.py)), concatenated parts
and compared R0-R10 with fresh CPU synth on both chips. All **120,205
frames per chip (40:04.10)** matched. Re-rendering these decoded frames
reproduced all 20 continuous MP3s byte-for-byte in the same environment.
Every MP3 decoded to the expected duration and non-silent audio. This
full audit was run separately, not by the default six-test suite.

## Alternative profiles and Vector-06C feasibility

See [format.md](docs/format.md) for the detailed budget. `dac` and
`stream` are waveform playback, not ordinary tracker music. R7=63,
nearest sums of three or six nonlinear volume levels, optionally PIT
mode 0 pulse area. Stream uses 10 kHz (<5 kHz audio bandwidth); DAC uses
50 kHz. Ideal pulse integration ignores PWM leakage and write skew. On
the short fixtures the 50 kHz model yielded ~37-51 dB gain-adjusted SNR
on one AY, 73-84 on two, 86-101 with timer. Do not promise these numbers
on physical hardware.

The 3 MHz 8080 has 60 clocks per DAC sample. At 12 clocks per OUT, five
OUTs already consume that without data loads. All three one-chip volumes
changed on 56% of chiptune DAC samples. Not viable as implemented. At
10 kHz there are 300 clocks: optimistic unrolled unpacked loops estimate
114/228/250 clocks for one/two/two+timer before control overhead. One AY
is plausible; two are tight; timer is marginal. No high-rate Vector player
has been measured. For 50 Hz synth see the [bootable demo](v6turbosound/README.md).
v6emul `39a589e` supports two AYs at ports 15h/14h with FEh/FFh chip
selection. Physical dual playback needs a compatible expansion.

64 KiB main RAM plus up to eight 256 KiB RAM disks, four 820 KiB raw disk
images. Preload rather than assume sustained floppy reads. Removing
constant YM registers gives 30/60/70 KB/s at 10 kHz. Both 01 songs fit
individually in expanded RAM with one AY; only the chiptune fits unpacked
dual; neither fits unpacked dual-PIT. More storage cannot fix 50 kHz CPU
limits. Future work: preserve the current TS baseline, evaluate transient
and pitch stability by listening to complete songs, improve PT3 compression
without changing register values, and test playlist transitions in Ay_Emul.
