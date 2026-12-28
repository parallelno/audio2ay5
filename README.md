# audio2ay5

Convert audio to AY-3-8910 register streams, play them or render MP3/WAV.
Requires Python 3.11+, NumPy and FFmpeg (including `ffplay` for listening and
`libmp3lame` for MP3). Synth rendering also uses `g++` on PATH and
`tools\v6emul\libs\v6core` or sibling `..\v6emul\libs\v6core` to build the chip bridge.
No model weights, GPU or stems needed.

## Vector-06C TurboSound demo

For the [100 Hz player](v6turbosound100hz/README.md), edit
[fdd_tracks100hz.txt](fdd_tracks100hz.txt) and run `make fdd100hz` or
`make run100hz`. It reconverts the original audio and keeps per-register
ZX0 streams compressed in the RAM disks.

The 50 Hz player uses the same compressed RAM playback with cached
50 Hz TurboSound exports. To hear [synth changes](docs/format.md#50-hz-playback)
on an existing playlist, rerun `convert_turbo.bat` on the source audio
before rebuilding. `make` only converts missing exports.

Edit [fdd_tracks.txt](fdd_tracks.txt) to select songs in playback order.
From the repository root, `make` builds `v6turbosound\build\turbo.fdd`
from the corresponding local TurboSound batch exports. `make run` builds it
and launches the executable specified by `DEVECTOR`. For just the two
tracked songs, run `python v6turbosound\build.py`. See the
[player guide](v6turbosound/README.md) for the toolchain, playback and video capture.

## Batch conversion for Ay_Emul

Double-click `convert_turbo.bat` for all songs in `samples\long_suno`,
`samples\long_real` and `samples\long_chiptunes`. Or drag files/folders
onto it. From PowerShell in the project directory:

```powershell
.\convert_turbo.bat
.\convert_turbo.bat "samples\long_suno\PixelQuest(1).mp3"
.\convert_turbo.bat --device cpu "samples\long_real"
```

Output: `results\turbo\<input folder name>\`. Open the `.ts` in Ay_Emul
or, for multipart songs, open the `.m3u` with all numbered TS parts in
the same directory. Disable single-track repeat. Playback can pause or
reset phase between parts. Each song also gets one continuous MP3 from
the same two register streams. Every batch uses 50 Hz synth, no PIT.
Folders are scanned nonrecursively. Existing matching outputs are replaced;
use unique parent folder names and song stems. See [HANDOFF.md](HANDOFF.md)
for migration, history, test results and limitations.

## Setup and individual conversions

Run from `audio2ay5` in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-gpu.txt
python source\audio2ay.py convert ..\audio2ay3\samples\short\trumpet.ogg song.ym --mode dual-pit
python source\audio2ay.py render song.ym preview.mp3 --mode dual-pit
python source\audio2ay.py play song.ym --mode dual-pit
```

The local `.venv` is already prepared on the benchmark machine. Use
`.\.venv\Scripts\python.exe` directly if activation is unavailable.
`convert --device auto` (default) selects CUDA when CuPy and an NVIDIA
device are available, otherwise warns and uses NumPy. `--device gpu`
requires CUDA; `--device cpu` skips GPU startup. For CPU-only installs
use `requirements.txt` instead. The GPU requirements target CUDA 12.
GPU acceleration batches the nearest-level searches and register gathers
for DAC/stream and the overlapping FFTs for synth. Voice tracking, file
I/O and MP3 encoding stay on CPU. The device changes speed, not quality.

Use the **same `--mode`** on each command: `ay` (default, one chip),
`dual` (two), or `dual-pit` (two plus i8253 counter 0). Pass the first
`.ym` path; keep the matching `.ay2.ym` and `.pit` files together. A smaller
mode plays just those devices, not a downmix. Use a different basename for
each conversion; outputs are overwritten. `render` also accepts a `.wav`
destination. Only the register files are needed after conversion.

### Playing both chips in Ay_Emul

Open `01_synth_dual.ts` directly **inside Ay_Emul** (not a video
player). This is a Turbo Sound pair of PT3 modules, not MPEG transport
stream video. Use AY-3-8910, 1.75 MHz and 50 Hz to match the source.
Stereo panning and the player's volume model can affect the sound.

```powershell
python source\audio2ay.py turbo results\long_chiptunes\01_synth_dual.ym results\long_chiptunes\01_synth_dual.ts
python source\audio2ay.py render results\long_chiptunes\01_synth_dual-pit.ym results\long_chiptunes\01_synth_dual-pit.wav --mode dual-pit
```

`turbo` reads the two 50 Hz YM files and encodes their register changes
as tracker commands, not sampled audio. It uses PT3 sample offsets for
exact tone periods. The format fits up to 85 patterns of 64 frames and
65,535 bytes per chip; split longer songs before conversion. It does not
support `dac` or `stream`. Format reference: Sergey Bulba's
[Ay_Emul 2.9](https://bulba.untergrund.net/progr_e.htm), `Players.pas`.

Turbo Sound has no i8253. For both chips **plus** timer open the `.wav`
above in Ay_Emul instead. This plays a lossless render, not live timer
emulation. Do not use `turbo` on a PIT arrangement expecting the bass
to be included; only its AY voices will be exported.

**Comparing with a single-chip YM player:** `01_synth_dual.ym` contains
only AY1. Compare it to `01_synth_dual.ay1.mp3`, not the full mix
`01_synth_dual.mp3`. The second chip is `01_synth_dual.ay2.ym` and has
its own `.ay2.mp3`. The same naming applies to `dual-pit`; its full mix
also requires the `.pit` file. The split clips are independently normalized.

```powershell
python source\audio2ay.py render results\long_chiptunes\01_synth_dual-pit.ym first.mp3 --mode ay
python source\audio2ay.py render results\long_chiptunes\01_synth_dual-pit.ay2.ym second.mp3 --mode ay
python source\audio2ay.py render results\long_chiptunes\01_synth_dual-pit.ym mix.mp3 --mode dual-pit
```

| `convert --profile` | Frames/s | Use | Dual + PIT data/s |
|---|---:|---|---:|
| `dac` (default) | 50,000 | Closest mono waveform, fast host or external streamer | 1.70 MB |
| `stream` | 10,000 | Lower write rate, audio bandwidth below 5 kHz | 340 kB |
| `synth` | 50 | Compact chip music using tones, noise and optional timer bass | 1.7 kB |

```powershell
python source\audio2ay.py convert ..\audio2ay3\samples\long_real\00.m4a music.ym --profile synth --mode dual --seconds 12
python source\audio2ay.py render music.ym music.mp3 --mode dual
```

**Target limits:** See [Vector timing and storage](docs/format.md#vector-timing-and-storage).
Use `synth` for conventional 50 Hz playback. The DAC
profiles trade storage and I/O for fidelity. At 3 MHz there are only 60
CPU clocks per 50 kHz frame or 300 at 10 kHz. Six AY writes with register
selection plus a timer reload can require 13 OUT instructions before data
fetch and loop overhead. Do not assume stock hardware can sustain these
rates. The Vector demo supports only 50 Hz dual synth. v6emul `39a589e`
adds dual AY; the host bridge also supports older single-AY cores by mixing
two instances. Ordinary YM players may ignore high frame rates or lack dual/PIT support.
Conversion and playback buffer the track in memory; use `--seconds` for excerpts.

## Reproduce the comparison

### Full songs (01)

Run `python source\benchmark.py` in the GPU environment with `samples`
and the sibling audio2ay3 checkout present. It writes all three profiles
and all three modes for both complete tracks to `results\long_real` and
`results\long_chiptunes`, with matching MP3s and [benchmark.csv](results/benchmark.csv).
Example: `python source\audio2ay.py play results\long_real\01_synth_dual-pit.ym --mode dual-pit`.

RTX 4090, dual AY + PIT, DAC profile. Warm timing is median encode time
of three runs, including GPU transfers. CLI timing is one new process
per device, including startup, decode and file writes, excluding MP3.

| Track | Duration | Warm CPU / GPU | CLI CPU / GPU |
|---|---:|---:|---:|
| Real | 60.672 s | 228 / 51 ms | 662 / 892 ms |
| Chiptune | 32.960 s | 144 / 44 ms | 472 / 755 ms |

CPU and GPU register values matched in all 18 conversions. For single
invocations on these tracks, `--device cpu` was faster overall. CUDA
benefits repeated encoding within a running Python process.

Full-song MP3 spectral similarity, two AYs without timer:

| Track | v3 dual | v4 synth | v4 stream | v4 DAC |
|---|---:|---:|---:|---:|
| Real | 0.660 | 0.783 | 0.931 | 0.999 |
| Chiptune | 0.721 | 0.823 | 0.826 | 0.998 |

The v3 references are the bundled `demucs-ft_dual` MP3s. The metric
below compares the common time span without shifting either recording.
Only `synth` matches v3's register update rate.

### Short regression tests and excerpts (00)

With `audio2ay3` checked out next to this folder:

```powershell
python source\test_audio.py -v
```

Tests convert all five `samples\short` recordings in all nine combinations,
reload the registers and encode/decode each MP3. They also compare the first
12 seconds of `00.m4a` in two sample folders against the corresponding
`results\demucs-ft_dual` MP3s from audio2ay3 revision `7dd8163`.

| Input | v3 dual | v4 dual synth | v4 dual DAC |
|---|---:|---:|---:|
| long_real | 0.609 | 0.704 | 1.000 (0.9998) |
| long_chiptunes | 0.661 | 0.811 | 0.998 |

Metric: cosine similarity of time-aligned square-root FFT magnitudes on
2048-sample Hann windows at 50 kHz, after MP3 decoding. Higher is closer
in this metric; it is not a listening test, a phase comparison or proof
of hardware fidelity. The 50 Hz comparison is the like-for-like rate test.
See [design and register format](docs/format.md) for assumptions.
