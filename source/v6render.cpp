#include "core/sound_ay8910.h"
#include "core/timer_i8253.h"

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

static void write_frame(SoundAY8910& ay, const uint8_t* frame) {
    for (int reg = 0; reg < 11; ++reg) {
        ay.Write(1, reg);
        ay.Write(0, frame[reg]);
    }
}

extern "C" EXPORT void render_synth(const uint8_t* first, const uint8_t* second,
                                    const uint16_t* pit, size_t count, float* pcm) {
    SoundAY8910 a, b;
    AYWrapper left(a), right(b);
    dev::TimerI8253 timer;
    if (pit) {
        // Start with a settled ultrasonic idle carrier, not a startup transient.
        timer.Write(3, 0x36);
        timer.Write(0, 2);
        timer.Write(0, 0);
        for (int tick = 0; tick < 30; ++tick)
            timer.Clock(1);
    }
    for (size_t frame = 0; frame < count; ++frame) {
        write_frame(a, first + 16 * frame);
        if (second)
            write_frame(b, second + 16 * frame);
        if (pit) {
            timer.Write(0, pit[frame] & 255);
            timer.Write(0, pit[frame] >> 8);
        }
        for (int sample = 0; sample < 1000; ++sample) {
            float sum = 0;
            for (int tick = 0; tick < 30; ++tick) {
                sum += left.Clock(2);
                if (second)
                    sum += right.Clock(2);
                if (pit)
                    sum += timer.Clock(1);
            }
            *pcm++ = sum / 30;
        }
    }
}
