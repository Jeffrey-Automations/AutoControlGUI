/* ac_frame_hook.h - what the frame hook's own modules (ac_frame_hook.c, ac_frame_d3d9.c) share. */
#ifndef AC_FRAME_HOOK_H
#define AC_FRAME_HOOK_H

#include <windows.h>
#include "ac_frame_shared.h"
#include "ac_frame_convert.h"

extern FrameHeader *g_header;
extern CRITICAL_SECTION g_lock;

/* Publish rows of a back buffer in the section, converted to 8-bit BGRA. */
void publish_rows(const BYTE *source, SIZE_T pitch, UINT width, UINT height, PixelKind kind, Curve curve);

/* Create the Direct3D 9 hooks when the program has Direct3D 9 loaded (MinHook is initialised). */
void hook_d3d9(void);

/* Answer Direct3DCreate9 with a 9Ex object where the program's desktop is not on show (ac_frame_d3d9ex.c);
   made as d3d9.dll loads, before the program can call it. */
void hook_d3d9_upgrade(HMODULE d3d9);

#endif
