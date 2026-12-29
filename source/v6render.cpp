#include "core/sound_ay8910.h"
#include "core/timer_i8253.h"

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

template<class Chip>
static void write_frame(Chip& ay, const uint8_t* frame) {
    for (int reg = 0; reg < 11; ++reg) {
        ay.Write(1, reg);
        ay.Write(0, frame[reg]);
    }
}

extern "C" EXPORT void render_synth(const uint8_t* first, const uint8_t* second,
                                    const uint16_t* pit, int pit_channels, size_t count,
                                    int samples_per_frame, float* pcm) {
#if V6_TURBOSOUND
    TurboSound pair;
    AYWrapper mixer(pair);
#else
    SoundAY8910 a, b;
    AYWrapper left(a), right(b);
#endif
    dev::TimerI8253 timer;
    if (pit) {
        // Start with a settled ultrasonic idle carrier, not a startup transient.
        for (int ch = 0; ch < pit_channels; ++ch) {
            int counter = pit_channels == 2 ? ch + 1 : 0;
            timer.Write(3, 0x36 | (counter << 6));
            timer.Write(counter, 2);
            timer.Write(counter, 0);
        }
        for (int tick = 0; tick < 30; ++tick)
            timer.Clock(1);
    }
    for (size_t frame = 0; frame < count; ++frame) {
#if V6_TURBOSOUND
        pair.Write(1, 0xfe);
        write_frame(pair, first + 16 * frame);
        if (second) {
            pair.Write(1, 0xff);
            write_frame(pair, second + 16 * frame);
        }
#else
        write_frame(a, first + 16 * frame);
        if (second)
            write_frame(b, second + 16 * frame);
#endif
        for (int ch = 0; ch < pit_channels; ++ch) {
            int counter = pit_channels == 2 ? ch + 1 : 0;
            auto period = pit[frame * pit_channels + ch];
            timer.Write(counter, period & 255);
            timer.Write(counter, period >> 8);
        }
        for (int sample = 0; sample < samples_per_frame; ++sample) {
            float sum = 0;
            for (int tick = 0; tick < 30; ++tick) {
#if V6_TURBOSOUND
                sum += mixer.Clock(2);
#else
                sum += left.Clock(2);
                if (second)
                    sum += right.Clock(2);
#endif
                if (pit)
                    sum += timer.Clock(1);
            }
            *pcm++ = sum / 30;
        }
    }
}
