/* ac_frame_convert.c - see ac_frame_convert.h. */
#include <math.h>
#include "ac_frame_convert.h"

#define LINEAR_STEPS 4096                   /* sRGB encoding table: linear 0..1 in this many steps */
#define TEN_BITS 1024
#define PQ_PEAK_NITS 10000.0f
#define SDR_WHITE_NITS 203.0f               /* ITU-R BT.2408: graphics white in an HDR signal */
#define KNEE 0.8f                           /* light above this rolls off towards white */
#define PQ_M1 0.1593017578125f
#define PQ_M2 78.84375f
#define PQ_C1 0.8359375f
#define PQ_C2 18.8515625f
#define PQ_C3 18.6875f

static BYTE g_srgb[LINEAR_STEPS + 1];
static float g_pq[TEN_BITS];                /* a 10-bit PQ code as light, SDR white 1.0 */
static volatile LONG g_tables_ready;

/* BT.2020 primaries to BT.709 (ITU-R BT.2087), rows give R, G, B. */
static const float BT2020_TO_709[3][3] = {
    {1.6605f, -0.5876f, -0.0728f},
    {-0.1246f, 1.1329f, -0.0083f},
    {-0.0182f, -0.1006f, 1.1187f},
};

static void make_tables(void)
{
    int index;
    for (index = 0; index <= LINEAR_STEPS; index++) {
        float linear = (float)index / LINEAR_STEPS;
        float encoded = linear <= 0.0031308f ? linear * 12.92f : 1.055f * powf(linear, 1.0f / 2.4f) - 0.055f;
        g_srgb[index] = (BYTE)(encoded * 255.0f + 0.5f);
    }
    for (index = 0; index < TEN_BITS; index++) {
        float code = powf((float)index / (TEN_BITS - 1), 1.0f / PQ_M2);
        float numerator = code - PQ_C1 > 0.0f ? code - PQ_C1 : 0.0f;
        float nits = PQ_PEAK_NITS * powf(numerator / (PQ_C2 - PQ_C3 * code), 1.0f / PQ_M1);
        g_pq[index] = nits / SDR_WHITE_NITS;
    }
    MemoryBarrier();
    g_tables_ready = 1;                     /* a race only computes the same tables twice */
}

UINT ac_pixel_bytes(PixelKind kind)
{
    return kind == PIXELS_RGBA16F ? 8 : 4;
}

static float half_to_float(WORD half)
{
    int exponent = (half >> 10) & 0x1F;
    int mantissa = half & 0x3FF;
    float value;
    if (exponent == 0) {
        value = ldexpf((float)mantissa, -24);
    } else if (exponent == 31) {
        value = mantissa ? 0.0f : 65504.0f;  /* NaN as black, infinity as the largest half */
    } else {
        value = ldexpf((float)(mantissa | 0x400), exponent - 25);
    }
    return (half & 0x8000) ? -value : value;
}

/* Linear light (SDR white 1.0) to an sRGB byte, highlights rolled off. */
static BYTE shown(float light)
{
    if (!(light > 0.0f)) {
        return 0;
    }
    if (light > KNEE) {
        light = KNEE + (1.0f - KNEE) * (1.0f - expf(-(light - KNEE) / (1.0f - KNEE)));
    }
    return g_srgb[(int)(light * LINEAR_STEPS + 0.5f)];
}

static void put_light(BYTE *pixel, float red, float green, float blue, BOOL wide_gamut)
{
    if (wide_gamut) {
        float r = BT2020_TO_709[0][0] * red + BT2020_TO_709[0][1] * green + BT2020_TO_709[0][2] * blue;
        float g = BT2020_TO_709[1][0] * red + BT2020_TO_709[1][1] * green + BT2020_TO_709[1][2] * blue;
        float b = BT2020_TO_709[2][0] * red + BT2020_TO_709[2][1] * green + BT2020_TO_709[2][2] * blue;
        red = r;
        green = g;
        blue = b;
    }
    pixel[0] = shown(blue);
    pixel[1] = shown(green);
    pixel[2] = shown(red);
    pixel[3] = 255;
}

static void put_ten_bits(BYTE *pixel, DWORD value, BOOL red_low, Curve curve)
{
    UINT low = value & 0x3FF, middle = (value >> 10) & 0x3FF, high = (value >> 20) & 0x3FF;
    UINT red = red_low ? low : high, green = middle, blue = red_low ? high : low;
    if (curve == CURVE_PQ) {
        put_light(pixel, g_pq[red], g_pq[green], g_pq[blue], TRUE);
        return;
    }
    pixel[0] = (BYTE)(blue >> 2);
    pixel[1] = (BYTE)(green >> 2);
    pixel[2] = (BYTE)(red >> 2);
    pixel[3] = 255;
}

static void convert_row(BYTE *target, const BYTE *source, UINT width, PixelKind kind, Curve curve)
{
    UINT x;
    for (x = 0; x < width; x++, target += 4) {
        switch (kind) {
        case PIXELS_RGBA8:
            target[0] = source[x * 4 + 2];
            target[1] = source[x * 4 + 1];
            target[2] = source[x * 4];
            target[3] = source[x * 4 + 3];
            break;
        case PIXELS_RGB10A2:
        case PIXELS_BGR10A2:
            put_ten_bits(target, ((const DWORD *)source)[x], kind == PIXELS_RGB10A2, curve);
            break;
        case PIXELS_RGBA16F: {
            const WORD *half = (const WORD *)source + (SIZE_T)x * 4;
            put_light(target, half_to_float(half[0]), half_to_float(half[1]), half_to_float(half[2]), FALSE);
            break;
        }
        default:
            CopyMemory(target, source + x * 4, 4);
            break;
        }
    }
}

void ac_convert_rows(BYTE *target, const BYTE *source, SIZE_T pitch, UINT width, UINT height, PixelKind kind,
                     Curve curve)
{
    UINT row;
    if (kind != PIXELS_BGRA8 && !g_tables_ready) {
        make_tables();
    }
    for (row = 0; row < height; row++) {
        const BYTE *from = source + (SIZE_T)row * pitch;
        BYTE *to = target + (SIZE_T)row * width * 4;
        if (kind == PIXELS_BGRA8) {
            CopyMemory(to, from, (SIZE_T)width * 4);
        } else {
            convert_row(to, from, width, kind, curve);
        }
    }
}
