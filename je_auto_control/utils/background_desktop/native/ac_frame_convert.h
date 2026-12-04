/*
 * ac_frame_convert.h - turn a back buffer's rows into the 8-bit BGRA the section carries.
 *
 * 8-bit buffers are copied as they are. Deeper ones are converted:
 *   10-bit SDR             the top 8 bits of each channel (the values are already gamma encoded);
 *   10-bit HDR10           PQ (SMPTE ST 2084) decoded to light, BT.2020 primaries turned into BT.709,
 *                          SDR white at 203 nits (ITU-R BT.2408), highlights rolled off softly into
 *                          white, sRGB encoded;
 *   16-bit float (scRGB)   linear BT.709 with 1.0 as SDR white, rolled off and sRGB encoded the same way.
 */
#ifndef AC_FRAME_CONVERT_H
#define AC_FRAME_CONVERT_H

#include <windows.h>

typedef enum {
    PIXELS_BGRA8,       /* B, G, R, A bytes */
    PIXELS_RGBA8,       /* R, G, B, A bytes */
    PIXELS_RGB10A2,     /* 32 bits, red in the low 10 (DXGI R10G10B10A2, Vulkan A2B10G10R10, D3D9 A2B10G10R10) */
    PIXELS_BGR10A2,     /* 32 bits, blue in the low 10 (Vulkan A2R10G10B10, D3D9 A2R10G10B10) */
    PIXELS_RGBA16F      /* four half floats */
} PixelKind;

typedef enum {
    CURVE_SDR,          /* gamma-encoded values, shown as they are */
    CURVE_PQ,           /* HDR10: ST 2084 with BT.2020 primaries */
    CURVE_LINEAR        /* scRGB: linear light, 1.0 as SDR white */
} Curve;

/* Bytes one pixel of a kind takes in the source. */
UINT ac_pixel_bytes(PixelKind kind);

/* Write `height` rows of `width` pixels as 8-bit BGRA to `target`, tightly packed, from `source` rows
   `pitch` bytes apart. */
void ac_convert_rows(BYTE *target, const BYTE *source, SIZE_T pitch, UINT width, UINT height, PixelKind kind,
                     Curve curve);

#endif
