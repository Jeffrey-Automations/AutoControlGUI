/* gpu_colour.h - the colour the GPU test targets clear to, (25, g, 153) in sRGB, written in each encoding a
   back buffer can hold, so that a frame read back and converted to 8-bit sRGB shows (25, g, 153) again. */
#ifndef GPU_COLOUR_H
#define GPU_COLOUR_H

#include <math.h>

#define TARGET_RED 25
#define TARGET_BLUE 153
#define SDR_WHITE_NITS 203.0f

typedef enum { ENCODE_SDR, ENCODE_LINEAR, ENCODE_PQ } Encoding;

static float srgb_to_linear(float value)
{
    return value <= 0.04045f ? value / 12.92f : powf((value + 0.055f) / 1.055f, 2.4f);
}

static float pq_encode(float nits)
{
    const float m1 = 0.1593017578125f, m2 = 78.84375f, c1 = 0.8359375f, c2 = 18.8515625f, c3 = 18.6875f;
    float y = powf(nits / 10000.0f, m1);
    return powf((c1 + c2 * y) / (1.0f + c3 * y), m2);
}

/* The clear colour of a frame, as RGBA values for a back buffer of the given encoding. */
static void target_colour(int frame, Encoding encoding, float out[4])
{
    float srgb[3], linear[3];
    int index;
    srgb[0] = TARGET_RED / 255.0f;
    srgb[1] = ((frame * 23) % 256) / 255.0f;
    srgb[2] = TARGET_BLUE / 255.0f;
    out[3] = 1.0f;
    if (encoding == ENCODE_SDR) {
        for (index = 0; index < 3; index++) {
            out[index] = srgb[index];
        }
        return;
    }
    for (index = 0; index < 3; index++) {
        linear[index] = srgb_to_linear(srgb[index]);
    }
    if (encoding == ENCODE_LINEAR) {
        for (index = 0; index < 3; index++) {
            out[index] = linear[index];
        }
        return;
    }
    {   /* HDR10: BT.709 light into BT.2020 primaries (ITU-R BT.2087), SDR white at 203 nits, PQ coded */
        const float m[3][3] = {{0.6274f, 0.3293f, 0.0433f}, {0.0691f, 0.9195f, 0.0114f}, {0.0164f, 0.0880f, 0.8956f}};
        for (index = 0; index < 3; index++) {
            float wide = m[index][0] * linear[0] + m[index][1] * linear[1] + m[index][2] * linear[2];
            out[index] = pq_encode(wide * SDR_WHITE_NITS);
        }
    }
}

#endif
