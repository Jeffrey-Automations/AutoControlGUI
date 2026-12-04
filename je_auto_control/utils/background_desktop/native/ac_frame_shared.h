/*
 * ac_frame_shared.h - the section a frame is asked for and handed back through, shared by the frame hook
 * (ac_frame_hook.c, loaded into a program) and the Vulkan layer (ac_vk_layer.c, enabled at launch).
 *
 * AutoControl makes the section Local\AutoControlFrameHook_<pid> and writes a request number and the
 * window it wants; whichever of the two first presents a frame of that window claims the request, copies
 * the frame after the header and publishes it. The layout is _framehook.py's.
 */
#ifndef AC_FRAME_SHARED_H
#define AC_FRAME_SHARED_H

#include <windows.h>

#define HOOK_MAGIC 0x4B484641L              /* "AFHK": written by the frame hook once it is ready */
#define HEADER_BYTES 64
#define MAX_PIXEL_BYTES (4096L * 4096L * 4L) /* 64 MB: a 4096 x 4096 frame */
#define FORMAT_BGRA 1
#define FORMAT_RGBA 2
#define STATUS_OK 0
#define STATUS_UNSUPPORTED 2                /* a format, size or sample count not read */
#define STATUS_FAILED 3                     /* the copy itself failed */
#define STATUS_NO_API 4                     /* presented through an API not read */

typedef struct {
    volatile LONG magic;
    volatile LONG request;       /* written by AutoControl: ask for one more frame */
    volatile LONG served;        /* written here: the request a frame was copied for */
    volatile LONG window;        /* written by AutoControl: the top-level window wanted (0: any) */
    volatile LONG width, height, stride, format, bottom_up, status;
    volatile LONG claimed;       /* the request a presenter took on: one copy per request */
    volatile LONG parked_start;  /* written by AutoControl: the session started the program minimized, */
    volatile LONG park_x, park_y; /* to restore it here, past the screens' edge (physical pixels) */
    LONG reserved[2];
} FrameHeader;

/* Map the section AutoControl made for this process; NULL until it exists. */
static __inline FrameHeader *ac_open_section(void)
{
    wchar_t name[64];
    HANDLE section;
    void *view;
    wsprintfW(name, L"Local\\AutoControlFrameHook_%lu", GetCurrentProcessId());
    section = OpenFileMappingW(FILE_MAP_READ | FILE_MAP_WRITE, FALSE, name);
    if (section == NULL) {
        return NULL;
    }
    view = MapViewOfFile(section, FILE_MAP_READ | FILE_MAP_WRITE, 0, 0, 0);
    CloseHandle(section);                   /* the view keeps the section */
    return (FrameHeader *)view;
}

static __inline BYTE *ac_pixels(FrameHeader *header)
{
    return (BYTE *)header + HEADER_BYTES;
}

/* Whether a frame of `window` is asked for and not yet served. */
static __inline BOOL ac_wanted(const FrameHeader *header, HWND window)
{
    if (header == NULL || header->request == header->served || window == NULL) {
        return FALSE;
    }
    return header->window == 0 || (LONG)(LONG_PTR)GetAncestor(window, GA_ROOT) == header->window;
}

/* Take the open request on: TRUE for exactly one presenter, which must then publish. */
static __inline BOOL ac_claim(FrameHeader *header)
{
    LONG request = header->request;
    LONG claimed = header->claimed;
    if (claimed == request) {
        return FALSE;
    }
    return InterlockedCompareExchange(&header->claimed, request, claimed) == claimed;
}

static __inline void ac_publish(FrameHeader *header, LONG width, LONG height, LONG format, LONG bottom_up, LONG status)
{
    header->width = width;
    header->height = height;
    header->stride = width * 4;
    header->format = format;
    header->bottom_up = bottom_up;
    header->status = status;
    MemoryBarrier();
    header->served = header->claimed;
}

/* Commit the pages a frame of `bytes` takes: the section is only reserved, so a program that is never
   asked for a frame is charged for none of it. */
static __inline BOOL ac_room(FrameHeader *header, SIZE_T bytes)
{
    return VirtualAlloc(ac_pixels(header), bytes, MEM_COMMIT, PAGE_READWRITE) != NULL;
}

static __inline BOOL ac_fits(LONGLONG width, LONGLONG height)
{
    return width > 0 && height > 0 && width * height * 4 <= MAX_PIXEL_BYTES;
}

#endif
