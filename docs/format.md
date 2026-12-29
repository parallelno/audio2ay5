# Register format and playback model

audio2ay3 separates/transcribes music, assigns notes by priority and drops
excess voices. This loses timbre and sounds without stable pitches. Here
FFmpeg downmixes and resamples, then the converter removes DC and peak
normalizes. The two approaches below work directly from that mono signal.

## Waveform playback

Set R7 to 63, so that each mixer gate is high. Write R8, R9 and R10 on
each AY every frame. The encoder enumerates unordered combinations of
three or six 4-bit volume values, adds the nonlinear levels from v6emul's
`SoundAY8910::CStep`, and uses nearest representable sums. It avoids the
sparse high end of the ladder. The decoder sums those same levels, removes
the DC bias and peak normalizes. No original samples are embedded.

In `dual-pit`, configure i8253 counter 0 once in mode 0, binary, LSB only
(control 10h). Reload each frame. With `P = 1500000 / frame_rate`, count
`N` produces `P + 1 - N` high ticks per frame in steady state under the
emulator's terminal-count convention. A fixed reload delay shifts the
pulse train. The encoder searches the combined AY and pulse-area levels,
preferring proportional timer contribution for equal sums. The preview
integrates each pulse over a reload interval, **not** a cycle-accurate
simulation of GPIO writes, PWM carrier leakage or analog output filters.
Exact DAC curves, simultaneous writes and equal channel gains are idealizations.
Small hardware gain errors can dominate the calculated quantization error.

## 50 Hz playback

Every 20 ms (10, 5, 4 or 2.5 ms at 100, 200, 250 or 400 Hz in the demo), analyze centered 4096- and
2048-sample Hann windows at 50 kHz. Both use an 8192-point FFT. A change
in energy between the windows shifts the blend toward the shorter window
for attacks and releases. Interpolated local peaks are ranked by midrange
audibility and support from harmonics 2–5. The encoder suppresses odd
partials already covered by square waves and reserves channels for continuing
pitches before assigning new ones. Pitch changes below 0.4% on a matched
voice keep the previous frequency to reduce jitter.

Median levels near 1–3 and 3–8 kHz in the short window set the noise
level and period. Brighter bursts use a faster noise clock. Short-frame
RMS controls the overall dynamics, with energy reserved for percussion.
For `dual-pit`, sufficiently strong bass uses counter 0 in square wave
mode 3, binary LSB then MSB (control 36h). Divisor 2 idles above audibility.
The [native bridge](../source/v6render.cpp) calls v6emul's `AYWrapper`
and `TimerI8253` directly. It writes R0-R10 at each frame boundary,
preserves counters and noise state, and clocks 30,000 PIT ticks per frame.
It averages exactly 30 ticks per 50 kHz sample, not the emulator audio
ring buffer's `> 30` threshold. Only whole-track DC removal and peak
normalization precede output encoding. No source waveform is used. This
models simultaneous register updates, not individual CPU OUT timing.
Players using YM2149 levels, stereo separation, different chip clocks or
different filtering may sound different. Use AY-3-8910, mono, 1.75 MHz.

## Experimental floppy frames

`fit` keeps the classic two chips' R0–R10 layout (22 bytes). `fit-pit`
appends two little-endian 16-bit mode 3 divisors for PIT channels 1 and 2
at offsets 22 and 24. Divide 1.5 MHz by the divisor for the tone frequency;
2 is ultrasonic idle. PIT0 remains the tick source. The player writes the
low byte first on ports 0Ah and 09h, respectively. Each byte position is
compressed independently. This layout is internal to the floppy, not a
change to YM, TS or the single-timer `dual-pit` format.

## Vector timing and storage

At 3 MHz the 8080 has 300 clocks per 10 kHz sample and 60 per 50 kHz
sample. `cpu_i8080.cpp` charges 12 clocks per OUT (D3), 4 per MOV A,r,
12 per POP B. The [TurboSound demo](../v6turbosound/README.md) uses two
AY chips on shared ports at 50 Hz. The following limits concern faster
waveform playback, not the demo.

* **50 kHz:** a frame changing all three AY volumes needs at least five
  OUTs even if the first register is preselected. That consumes all 60
  clocks before loading any data. More storage cannot solve this.
* **10 kHz:** a dedicated unrolled player could preload R8/R9/R10 numbers
  in three registers, POP pairs of unpacked volume bytes via SP, and
  alternate MOV A,r and OUT for selection and data. That is 38 clocks
  per volume on average, or 114/228 for one/two chips, plus about 22 for
  a timer reload. This excludes looping, bank changes, unpacking, interrupts
  and disk I/O. It requires careful timing, a non-stack execution loop
  and interrupts disabled. Sequential updates introduce glitches absent
  from the ideal DAC preview. No target player has been measured.

The emulator allows 64 KiB main RAM and eight 256 KiB RAM disks (2 MiB
banked total). Each of four floppy images is 820 KiB raw. Do not stream
16-byte YM snapshots directly: remove constant registers first. At 10 kHz:

| Mode | Unpacked B/s | 32.96 s bytes | 60.672 s bytes | Nibble-packed B/s |
|---|---:|---:|---:|---:|
| One AY | 30,000 | 988,800 | 1,820,160 | 15,000 |
| Two AYs | 60,000 | 1,977,600 | 3,640,320 | 30,000 |
| Two + PIT | 70,000 | 2,307,200 | 4,247,040 | 40,000 |

These are proposed playback layouts, not the current YM files. PIT counts
fit one byte. Preloading unpacked single AY fits both tracks in expanded
RAM; dual fits the chiptune only. Packing adds CPU cost. The longer dual
+ PIT track still needs 2,426,880 bytes packed. The FDC model hands out
bytes on reads and has a watchdog; it does not demonstrate sustained
physical disk throughput. Even assuming 250 kbit/s, 31,250 B/s is a raw
ceiling before sector gaps, seeks and CPU servicing. Prefer preloading
from disks, not relying on uninterrupted real-time floppy reads.

## Files and ports

* One uncompressed YM6 per AY, 1.75 MHz, frame-major 16-byte snapshots,
  R13 = FFh (no envelope restart). `render` and `play` target the subset
  generated here, not arbitrary YM songs or ZXAY executable files.
* `.pit` = ASCII `PIT4`, little-endian uint16 frame rate, uint32 frame
  count, then one little-endian uint16 count per frame. Mode follows the
  frame rate as above. Load only the low byte for mode 0.
* v6emul `39a589e` uses 15h for chip selection (FEh first, FFh second)
  and register selection (00h-0Fh), 14h for data, 08h for PIT control
  and 0Bh for counter 0. A physical Vector needs TurboSound-compatible hardware.

Reference: `tools\v6emul\libs\v6core` (`include\core\sound_ay8910.h`,
`src\timer_i8253.cpp`, `src\io.cpp`, `src\audio.cpp`).
