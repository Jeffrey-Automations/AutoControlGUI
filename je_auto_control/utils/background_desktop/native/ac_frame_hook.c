/*
 * ac_frame_hook.c - read a GPU-drawn window's frame from inside the program that draws it.
 *
 * AutoControl loads this library into a program it launched itself on a background desktop, and only
 * when the picture Windows composes is blank: a window created while the session is locked, or one on
 * a hidden desktop, is never composed, yet the program keeps drawing. The library copies one frame
 * when asked, just before the program hands it to Windows:
 *
 *   OpenGL      SwapBuffers and wglSwapBuffers are wrapped, and the back buffer is read with
 *               glReadPixels (the program's read framebuffer, pack buffer and pack state are put back);
 *   Direct3D 9  in ac_frame_d3d9.c;
 *   Direct3D 11 the DXGI swap chain's Present and Present1 are wrapped, and the back buffer is copied
 *               through a staging texture;
 *   Direct3D 12 the same Present wrappers copy the current back buffer into a readback buffer on the
 *               program's own direct queue (remembered by wrapping ExecuteCommandLists), so the copy
 *               runs after what the program drew, and wait for it with a fence.
 *
 * HDR back buffers (10-bit, 16-bit float) are converted to 8 bits (ac_frame_convert.c); the colour
 * space a program gives its swap chain is remembered by wrapping SetColorSpace1. Vulkan has a layer of
 * its own (ac_vk_layer.c). The wrappers are made through ac_hook.h: inline hooks (MinHook, vendored unmodified in minhook/,
 * BSD 2-clause), so every caller is caught: one that found the function through GetProcAddress as much
 * as one that imports it.
 *
 * AutoControl loads the library as a program it launched starts (and into any other program of the
 * session when a picture comes back blank), so it is there before the program makes its swap chains.
 * It brings no GPU module of its own into the program: each API is hooked once its module is loaded,
 * the ones already there at once and the rest as the loader announces them (LdrRegisterDllNotification).
 *
 * Nothing is copied unless AutoControl asked for a frame, so a program pays nothing otherwise. The
 * request and the frame travel through the section ac_frame_shared.h describes.
 */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <GL/gl.h>
#include <d3d11.h>
#include <d3d12.h>
#include <dxgi1_6.h>
#include "ac_hook.h"
#include "ac_frame_hook.h"

#define GL_BGRA_EXT_VALUE 0x80E1
#define GL_READ_FRAMEBUFFER_VALUE 0x8CA8
#define GL_READ_FRAMEBUFFER_BINDING_VALUE 0x8CAA
#define GL_PIXEL_PACK_BUFFER_VALUE 0x88EB
#define GL_PIXEL_PACK_BUFFER_BINDING_VALUE 0x88ED
#define PRESENT_SLOT 8                      /* IDXGISwapChain::Present */
#define PRESENT1_SLOT 22                    /* IDXGISwapChain1::Present1 */
#define SET_COLOR_SPACE_SLOT 38             /* IDXGISwapChain3::SetColorSpace1 */
#define EXECUTE_SLOT 10                     /* ID3D12CommandQueue::ExecuteCommandLists */
#define COPY_WAIT_MS 2000
#define COLOR_SPACES 32                     /* swap chains whose colour space is remembered */
#define LDR_DLL_LOADED 1

/* OpenGL is called through pointers taken from the program's opengl32.dll once it has one. */
typedef void (APIENTRY *GetIntegerFn)(GLenum, GLint *);
typedef void (APIENTRY *ReadBufferFn)(GLenum);
typedef void (APIENTRY *PixelStoreFn)(GLenum, GLint);
typedef void (APIENTRY *ReadPixelsFn)(GLint, GLint, GLsizei, GLsizei, GLenum, GLenum, void *);
typedef PROC (WINAPI *GetProcFn)(LPCSTR);
typedef HGLRC (WINAPI *CurrentContextFn)(void);
typedef BOOL (WINAPI *SetPixelFormatFn)(HDC, int, const PIXELFORMATDESCRIPTOR *);
typedef HGLRC (WINAPI *CreateContextFn)(HDC);
static SetPixelFormatFn g_set_pixel_format;
static CreateContextFn g_create_context;
static GetIntegerFn gl_get_integer;
static ReadBufferFn gl_read_buffer;
static PixelStoreFn gl_pixel_store;
static ReadPixelsFn gl_read_pixels;
static GetProcFn gl_get_proc;
static CurrentContextFn gl_current_context;
#define glGetIntegerv gl_get_integer
#define glReadBuffer gl_read_buffer
#define glPixelStorei gl_pixel_store
#define glReadPixels gl_read_pixels
#define wglGetProcAddress gl_get_proc
#define wglGetCurrentContext gl_current_context

/* The loader's notification of a module loaded (ntdll's LdrRegisterDllNotification). */
typedef struct {
    USHORT length, maximum;
    PWSTR buffer;
} LoaderString;
typedef struct {
    ULONG flags;
    const LoaderString *full_name;
    const LoaderString *base_name;
    PVOID base;
    ULONG size;
} LoadedModule;
typedef VOID (CALLBACK *NotificationFn)(ULONG, const LoadedModule *, PVOID);
typedef LONG (NTAPI *RegisterNotificationFn)(ULONG, NotificationFn, PVOID, PVOID *);
typedef HRESULT (WINAPI *CreateD3D11Fn)(IDXGIAdapter *, D3D_DRIVER_TYPE, HMODULE, UINT, const D3D_FEATURE_LEVEL *,
                                        UINT, UINT, const DXGI_SWAP_CHAIN_DESC *, IDXGISwapChain **,
                                        ID3D11Device **, D3D_FEATURE_LEVEL *, ID3D11DeviceContext **);

typedef BOOL (WINAPI *SwapFn)(HDC);
typedef void (APIENTRY *BindFn)(GLenum, GLuint);
typedef HRESULT (STDMETHODCALLTYPE *PresentFn)(IDXGISwapChain *, UINT, UINT);
typedef HRESULT (STDMETHODCALLTYPE *Present1Fn)(IDXGISwapChain1 *, UINT, UINT, const DXGI_PRESENT_PARAMETERS *);
typedef HRESULT (STDMETHODCALLTYPE *ColorSpaceFn)(IDXGISwapChain3 *, DXGI_COLOR_SPACE_TYPE);
typedef void (STDMETHODCALLTYPE *ExecuteFn)(ID3D12CommandQueue *, UINT, ID3D12CommandList *const *);
typedef HRESULT (WINAPI *CreateDeviceFn)(IUnknown *, D3D_FEATURE_LEVEL, REFIID, void **);

typedef struct {
    void *chain;
    DXGI_COLOR_SPACE_TYPE space;
} ChainColorSpace;

FrameHeader *g_header;
CRITICAL_SECTION g_lock;
static SwapFn g_gdi_swap, g_wgl_swap;
static PresentFn g_present;
static Present1Fn g_present1;
static ColorSpaceFn g_set_color_space;
static ExecuteFn g_execute;
static ID3D12CommandQueue *g_queue;         /* the last direct queue that ran the program's work (held) */
static SRWLOCK g_queue_lock = SRWLOCK_INIT;
static ChainColorSpace g_spaces[COLOR_SPACES];
static LONG g_next_space;
static SRWLOCK g_space_lock = SRWLOCK_INIT;

void publish_rows(const BYTE *source, SIZE_T pitch, UINT width, UINT height, PixelKind kind, Curve curve)
{
    if (!ac_room(g_header, (SIZE_T)width * height * 4)) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_FAILED);
        return;
    }
    ac_convert_rows(ac_pixels(g_header), source, pitch, width, height, kind, curve);
    ac_publish(g_header, (LONG)width, (LONG)height, FORMAT_BGRA, 0, STATUS_OK);
}

/* ---- OpenGL -------------------------------------------------------------------------------- */

/* The program's GL state glReadPixels depends on, kept to be put back. */
typedef struct {
    GLint read_framebuffer, pack_buffer, read_buffer, alignment, row_length, skip_rows, skip_pixels;
    BindFn bind_framebuffer, bind_buffer;
} GlReadState;

static void gl_take_over(GlReadState *state)
{
    state->bind_framebuffer = (BindFn)wglGetProcAddress("glBindFramebuffer");
    state->bind_buffer = (BindFn)wglGetProcAddress("glBindBuffer");
    state->read_framebuffer = state->pack_buffer = 0;
    glGetIntegerv(GL_READ_BUFFER, &state->read_buffer);
    glGetIntegerv(GL_PACK_ALIGNMENT, &state->alignment);
    glGetIntegerv(GL_PACK_ROW_LENGTH, &state->row_length);
    glGetIntegerv(GL_PACK_SKIP_ROWS, &state->skip_rows);
    glGetIntegerv(GL_PACK_SKIP_PIXELS, &state->skip_pixels);
    if (state->bind_framebuffer != NULL) {
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING_VALUE, &state->read_framebuffer);
        state->bind_framebuffer(GL_READ_FRAMEBUFFER_VALUE, 0);
    }
    if (state->bind_buffer != NULL) {
        glGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING_VALUE, &state->pack_buffer);
        state->bind_buffer(GL_PIXEL_PACK_BUFFER_VALUE, 0);
    }
    glReadBuffer(GL_BACK);
    glPixelStorei(GL_PACK_ALIGNMENT, 4);
    glPixelStorei(GL_PACK_ROW_LENGTH, 0);
    glPixelStorei(GL_PACK_SKIP_ROWS, 0);
    glPixelStorei(GL_PACK_SKIP_PIXELS, 0);
}

static void gl_give_back(const GlReadState *state)
{
    glPixelStorei(GL_PACK_ALIGNMENT, state->alignment);
    glPixelStorei(GL_PACK_ROW_LENGTH, state->row_length);
    glPixelStorei(GL_PACK_SKIP_ROWS, state->skip_rows);
    glPixelStorei(GL_PACK_SKIP_PIXELS, state->skip_pixels);
    glReadBuffer((GLenum)state->read_buffer);
    if (state->bind_framebuffer != NULL) {
        state->bind_framebuffer(GL_READ_FRAMEBUFFER_VALUE, (GLuint)state->read_framebuffer);
    }
    if (state->bind_buffer != NULL) {
        state->bind_buffer(GL_PIXEL_PACK_BUFFER_VALUE, (GLuint)state->pack_buffer);
    }
}

static void serve_gl(HDC dc)
{
    HWND window = WindowFromDC(dc);
    RECT client;
    LONG width, height;
    GlReadState state;
    if (!ac_wanted(g_header, window) || wglGetCurrentContext() == NULL || !GetClientRect(window, &client)
        || !ac_claim(g_header)) {
        return;
    }
    width = client.right - client.left;
    height = client.bottom - client.top;
    EnterCriticalSection(&g_lock);
    if (!ac_fits(width, height)) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_UNSUPPORTED);
    } else if (!ac_room(g_header, (SIZE_T)width * height * 4)) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_FAILED);
    } else {
        gl_take_over(&state);
        glReadPixels(0, 0, width, height, GL_BGRA_EXT_VALUE, GL_UNSIGNED_BYTE, ac_pixels(g_header));
        gl_give_back(&state);
        ac_publish(g_header, width, height, FORMAT_BGRA, 1, STATUS_OK);
    }
    LeaveCriticalSection(&g_lock);
}

static BOOL WINAPI hooked_gdi_swap(HDC dc)
{
    serve_gl(dc);
    return g_gdi_swap(dc);
}

static BOOL WINAPI hooked_wgl_swap(HDC dc)
{
    serve_gl(dc);
    return g_wgl_swap(dc);
}

/* A window the session started minimized (off-screen mode) restored, without activating it, to its parking
   place: some OpenGL drivers make a window's surface the size the window has when its pixel format is set
   or its context made, and keep a minimized window's 0 x 0 for good. For the moment it is moved it has an
   empty region, so it draws nothing on a screen on the way (as the session's own parker does). */
static void restore_parked(HDC dc)
{
    HWND window = WindowFromDC(dc);
    HWND root = window != NULL ? GetAncestor(window, GA_ROOT) : NULL;
    WINDOWPLACEMENT placement;
    DPI_AWARENESS_CONTEXT previous;
    LONG width, height;
    if (g_header == NULL || !g_header->parked_start || root == NULL || !IsIconic(root)) {
        return;
    }
    previous = SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    placement.length = sizeof(placement);
    if (GetWindowPlacement(root, &placement)) {
        width = placement.rcNormalPosition.right - placement.rcNormalPosition.left;
        height = placement.rcNormalPosition.bottom - placement.rcNormalPosition.top;
        placement.rcNormalPosition.left = g_header->park_x;
        placement.rcNormalPosition.top = g_header->park_y;
        placement.rcNormalPosition.right = g_header->park_x + width;
        placement.rcNormalPosition.bottom = g_header->park_y + height;
        placement.showCmd = SW_SHOWNOACTIVATE;
        SetWindowRgn(root, CreateRectRgn(0, 0, 0, 0), FALSE);
        SetWindowPlacement(root, &placement);
        SetWindowPos(root, NULL, g_header->park_x, g_header->park_y, 0, 0,
                     SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER);
        SetWindowRgn(root, NULL, TRUE);
    }
    if (previous != NULL) {
        SetThreadDpiAwarenessContext(previous);
    }
}

static BOOL WINAPI hooked_set_pixel_format(HDC dc, int format, const PIXELFORMATDESCRIPTOR *descriptor)
{
    restore_parked(dc);
    return g_set_pixel_format(dc, format, descriptor);
}

static HGLRC WINAPI hooked_create_context(HDC dc)
{
    restore_parked(dc);
    return g_create_context(dc);
}

/* SetPixelFormat is wrapped from the start: gdi32 is there with user32, before any OpenGL is loaded. */
static void hook_pixel_format(void)
{
    if (g_set_pixel_format == NULL) {
        ac_hook_export(GetModuleHandleW(L"gdi32.dll"), "SetPixelFormat", (void *)hooked_set_pixel_format,
                       (void **)&g_set_pixel_format);
    }
}

/* gdi32's SwapBuffers calls opengl32's wglSwapBuffers: a frame is served once, by whichever runs first. */
static void hook_gl(void)
{
    HMODULE opengl = GetModuleHandleW(L"opengl32.dll");
    if (opengl == NULL || g_wgl_swap != NULL) {
        return;                                 /* no OpenGL yet, or hooked already */
    }
    gl_get_integer = (GetIntegerFn)(void *)GetProcAddress(opengl, "glGetIntegerv");
    gl_read_buffer = (ReadBufferFn)(void *)GetProcAddress(opengl, "glReadBuffer");
    gl_pixel_store = (PixelStoreFn)(void *)GetProcAddress(opengl, "glPixelStorei");
    gl_read_pixels = (ReadPixelsFn)(void *)GetProcAddress(opengl, "glReadPixels");
    gl_get_proc = (GetProcFn)(void *)GetProcAddress(opengl, "wglGetProcAddress");
    gl_current_context = (CurrentContextFn)(void *)GetProcAddress(opengl, "wglGetCurrentContext");
    if (gl_get_integer == NULL || gl_read_buffer == NULL || gl_pixel_store == NULL || gl_read_pixels == NULL
        || gl_get_proc == NULL || gl_current_context == NULL) {
        return;
    }
    ac_hook_export(GetModuleHandleW(L"gdi32.dll"), "SwapBuffers", (void *)hooked_gdi_swap, (void **)&g_gdi_swap);
    ac_hook_export(opengl, "wglSwapBuffers", (void *)hooked_wgl_swap, (void **)&g_wgl_swap);
    ac_hook_export(opengl, "wglCreateContext", (void *)hooked_create_context, (void **)&g_create_context);
}

/* ---- DXGI formats and colour spaces -------------------------------------------------------- */

/* How a DXGI format's pixels are read; FALSE for a format that is not. */
static BOOL dxgi_kind(DXGI_FORMAT format, PixelKind *kind)
{
    switch (format) {
    case DXGI_FORMAT_B8G8R8A8_UNORM:
    case DXGI_FORMAT_B8G8R8A8_UNORM_SRGB:
    case DXGI_FORMAT_B8G8R8X8_UNORM:
        *kind = PIXELS_BGRA8;
        return TRUE;
    case DXGI_FORMAT_R8G8B8A8_UNORM:
    case DXGI_FORMAT_R8G8B8A8_UNORM_SRGB:
        *kind = PIXELS_RGBA8;
        return TRUE;
    case DXGI_FORMAT_R10G10B10A2_UNORM:
        *kind = PIXELS_RGB10A2;
        return TRUE;
    case DXGI_FORMAT_R16G16B16A16_FLOAT:
        *kind = PIXELS_RGBA16F;
        return TRUE;
    default:
        return FALSE;
    }
}

static HRESULT STDMETHODCALLTYPE hooked_set_color_space(IDXGISwapChain3 *chain, DXGI_COLOR_SPACE_TYPE space)
{
    HRESULT result = g_set_color_space(chain, space);
    int index;
    if (SUCCEEDED(result)) {
        AcquireSRWLockExclusive(&g_space_lock);
        for (index = 0; index < COLOR_SPACES && g_spaces[index].chain != chain; index++) {
        }
        if (index == COLOR_SPACES) {
            index = g_next_space;
            g_next_space = (g_next_space + 1) % COLOR_SPACES;
        }
        g_spaces[index].chain = chain;
        g_spaces[index].space = space;
        ReleaseSRWLockExclusive(&g_space_lock);
    }
    return result;
}

/* The colour space the display a swap chain shows on is in: HDR10 while Windows' HDR is on for it. */
static DXGI_COLOR_SPACE_TYPE display_space(IDXGISwapChain *chain)
{
    IDXGIOutput *output = NULL;
    IDXGIOutput6 *output6 = NULL;
    DXGI_OUTPUT_DESC1 desc;
    DXGI_COLOR_SPACE_TYPE space = DXGI_COLOR_SPACE_RGB_FULL_G22_NONE_P709;
    if (FAILED(IDXGISwapChain_GetContainingOutput(chain, &output))) {
        return space;                           /* a window on no display (hidden, parked): SDR */
    }
    if (SUCCEEDED(IDXGIOutput_QueryInterface(output, &IID_IDXGIOutput6, (void **)&output6))) {
        if (SUCCEEDED(IDXGIOutput6_GetDesc1(output6, &desc))) {
            space = desc.ColorSpace;
        }
        IDXGIOutput6_Release(output6);
    }
    IDXGIOutput_Release(output);
    return space;
}

/* How a swap chain's values are encoded: 16-bit float is scRGB; 10-bit is HDR10 when the program said so
   (SetColorSpace1, seen since the hook was loaded) or, when it said nothing the hook saw, when the display
   it shows on is in HDR. */
static Curve chain_curve(IDXGISwapChain *chain, PixelKind kind)
{
    IDXGISwapChain3 *chain3 = NULL;
    DXGI_COLOR_SPACE_TYPE space = DXGI_COLOR_SPACE_RGB_FULL_G22_NONE_P709;
    BOOL seen = FALSE;
    int index;
    if (kind == PIXELS_RGBA16F) {
        return CURVE_LINEAR;
    }
    if (kind != PIXELS_RGB10A2 || FAILED(IDXGISwapChain_QueryInterface(chain, &IID_IDXGISwapChain3, (void **)&chain3))) {
        return CURVE_SDR;
    }
    AcquireSRWLockShared(&g_space_lock);
    for (index = 0; index < COLOR_SPACES; index++) {
        if (g_spaces[index].chain == (void *)chain3) {
            space = g_spaces[index].space;
            seen = TRUE;
        }
    }
    ReleaseSRWLockShared(&g_space_lock);
    IDXGISwapChain3_Release(chain3);
    if (!seen) {
        space = display_space(chain);
    }
    return space == DXGI_COLOR_SPACE_RGB_FULL_G2084_NONE_P2020 ? CURVE_PQ : CURVE_SDR;
}

/* ---- Direct3D 11 --------------------------------------------------------------------------- */

/* The frame of a Direct3D 11 swap chain; FALSE (nothing published) when it is not one. */
static BOOL serve_d3d11(IDXGISwapChain *chain)
{
    ID3D11Texture2D *back = NULL, *staging = NULL;
    ID3D11Device *device = NULL;
    ID3D11DeviceContext *context = NULL;
    D3D11_TEXTURE2D_DESC texture;
    D3D11_MAPPED_SUBRESOURCE mapped;
    PixelKind kind;
    BOOL published = FALSE;
    if (FAILED(IDXGISwapChain_GetBuffer(chain, 0, &IID_ID3D11Texture2D, (void **)&back))) {
        return FALSE;
    }
    ID3D11Texture2D_GetDesc(back, &texture);
    if (!dxgi_kind(texture.Format, &kind) || texture.SampleDesc.Count != 1 || !ac_fits(texture.Width, texture.Height)) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_UNSUPPORTED);
        ID3D11Texture2D_Release(back);
        return TRUE;
    }
    ID3D11Texture2D_GetDevice(back, &device);
    ID3D11Device_GetImmediateContext(device, &context);
    texture.Usage = D3D11_USAGE_STAGING;
    texture.BindFlags = 0;
    texture.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    texture.MiscFlags = 0;
    texture.MipLevels = 1;
    texture.ArraySize = 1;
    if (SUCCEEDED(ID3D11Device_CreateTexture2D(device, &texture, NULL, &staging))) {
        ID3D11DeviceContext_CopyResource(context, (ID3D11Resource *)staging, (ID3D11Resource *)back);
        if (SUCCEEDED(ID3D11DeviceContext_Map(context, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &mapped))) {
            publish_rows((const BYTE *)mapped.pData, mapped.RowPitch, texture.Width, texture.Height, kind,
                         chain_curve(chain, kind));
            ID3D11DeviceContext_Unmap(context, (ID3D11Resource *)staging, 0);
            published = TRUE;
        }
        ID3D11Texture2D_Release(staging);
    }
    if (!published) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_FAILED);
    }
    ID3D11DeviceContext_Release(context);
    ID3D11Device_Release(device);
    ID3D11Texture2D_Release(back);
    return TRUE;
}

/* ---- Direct3D 12 --------------------------------------------------------------------------- */

static void remember_queue(ID3D12CommandQueue *queue)
{
    D3D12_COMMAND_QUEUE_DESC description;
    ID3D12CommandQueue *old = NULL;
    if (queue == g_queue) {
        return;
    }
    ID3D12CommandQueue_GetDesc(queue, &description);
    if (description.Type != D3D12_COMMAND_LIST_TYPE_DIRECT) {
        return;
    }
    AcquireSRWLockExclusive(&g_queue_lock);
    if (g_queue != queue) {
        ID3D12CommandQueue_AddRef(queue);
        old = g_queue;
        g_queue = queue;
    }
    ReleaseSRWLockExclusive(&g_queue_lock);
    if (old != NULL) {
        ID3D12CommandQueue_Release(old);
    }
}

static void STDMETHODCALLTYPE hooked_execute(ID3D12CommandQueue *queue, UINT count, ID3D12CommandList *const *lists)
{
    remember_queue(queue);
    g_execute(queue, count, lists);
}

/* The remembered queue, with a reference of the caller's, when it belongs to `device`. */
static ID3D12CommandQueue *queue_of(ID3D12Device *device)
{
    ID3D12CommandQueue *queue;
    ID3D12Device *owner = NULL;
    AcquireSRWLockShared(&g_queue_lock);
    queue = g_queue;
    if (queue != NULL) {
        ID3D12CommandQueue_AddRef(queue);
    }
    ReleaseSRWLockShared(&g_queue_lock);
    if (queue == NULL) {
        return NULL;
    }
    if (SUCCEEDED(ID3D12CommandQueue_GetDevice(queue, &IID_ID3D12Device, (void **)&owner))) {
        ID3D12Device_Release(owner);
        if (owner == device) {
            return queue;
        }
    }
    ID3D12CommandQueue_Release(queue);
    return NULL;
}

static void transition(ID3D12GraphicsCommandList *list, ID3D12Resource *resource, D3D12_RESOURCE_STATES before,
                       D3D12_RESOURCE_STATES after)
{
    D3D12_RESOURCE_BARRIER barrier;
    ZeroMemory(&barrier, sizeof(barrier));
    barrier.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    barrier.Transition.pResource = resource;
    barrier.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
    barrier.Transition.StateBefore = before;
    barrier.Transition.StateAfter = after;
    ID3D12GraphicsCommandList_ResourceBarrier(list, 1, &barrier);
}

static ID3D12Resource *readback_buffer(ID3D12Device *device, UINT64 bytes)
{
    D3D12_HEAP_PROPERTIES heap;
    D3D12_RESOURCE_DESC description;
    ID3D12Resource *buffer = NULL;
    ZeroMemory(&heap, sizeof(heap));
    ZeroMemory(&description, sizeof(description));
    heap.Type = D3D12_HEAP_TYPE_READBACK;
    description.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
    description.Width = bytes;
    description.Height = 1;
    description.DepthOrArraySize = 1;
    description.MipLevels = 1;
    description.SampleDesc.Count = 1;
    description.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
    if (FAILED(ID3D12Device_CreateCommittedResource(device, &heap, D3D12_HEAP_FLAG_NONE, &description,
                                                    D3D12_RESOURCE_STATE_COPY_DEST, NULL, &IID_ID3D12Resource,
                                                    (void **)&buffer))) {
        return NULL;
    }
    return buffer;
}

/* Record and run the copy of `back` into `buffer` on `queue`, and wait for it. */
static BOOL run_copy(ID3D12Device *device, ID3D12CommandQueue *queue, ID3D12Resource *back, ID3D12Resource *buffer,
                     const D3D12_PLACED_SUBRESOURCE_FOOTPRINT *footprint)
{
    ID3D12CommandAllocator *allocator = NULL;
    ID3D12GraphicsCommandList *list = NULL;
    ID3D12Fence *fence = NULL;
    D3D12_TEXTURE_COPY_LOCATION target, source;
    HANDLE done = CreateEventW(NULL, FALSE, FALSE, NULL);
    BOOL copied = FALSE;
    if (done != NULL
        && SUCCEEDED(ID3D12Device_CreateCommandAllocator(device, D3D12_COMMAND_LIST_TYPE_DIRECT,
                                                         &IID_ID3D12CommandAllocator, (void **)&allocator))
        && SUCCEEDED(ID3D12Device_CreateCommandList(device, 0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator, NULL,
                                                    &IID_ID3D12GraphicsCommandList, (void **)&list))
        && SUCCEEDED(ID3D12Device_CreateFence(device, 0, D3D12_FENCE_FLAG_NONE, &IID_ID3D12Fence,
                                              (void **)&fence))) {
        ID3D12CommandList *lists[1];
        target.pResource = buffer;
        target.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
        target.PlacedFootprint = *footprint;
        source.pResource = back;
        source.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
        source.SubresourceIndex = 0;
        transition(list, back, D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_COPY_SOURCE);
        ID3D12GraphicsCommandList_CopyTextureRegion(list, &target, 0, 0, 0, &source, NULL);
        transition(list, back, D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_PRESENT);
        if (SUCCEEDED(ID3D12GraphicsCommandList_Close(list))) {
            lists[0] = (ID3D12CommandList *)list;
            g_execute(queue, 1, lists);
            copied = SUCCEEDED(ID3D12CommandQueue_Signal(queue, fence, 1))
                && SUCCEEDED(ID3D12Fence_SetEventOnCompletion(fence, 1, done))
                && WaitForSingleObject(done, COPY_WAIT_MS) == WAIT_OBJECT_0;
        }
    }
    if (fence != NULL) {
        ID3D12Fence_Release(fence);
    }
    if (list != NULL) {
        ID3D12GraphicsCommandList_Release(list);
    }
    if (allocator != NULL) {
        ID3D12CommandAllocator_Release(allocator);
    }
    if (done != NULL) {
        CloseHandle(done);
    }
    return copied;
}

/* Copy a Direct3D 12 back buffer out and publish it; FALSE when the copy failed. */
static BOOL read_d3d12(ID3D12Resource *back, const D3D12_RESOURCE_DESC *texture, PixelKind kind, Curve curve)
{
    ID3D12Device *device = NULL;
    ID3D12CommandQueue *queue;
    ID3D12Resource *buffer;
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint;
    UINT rows;
    UINT64 row_bytes, total;
    D3D12_RANGE range;
    void *data;
    BOOL published = FALSE;
    if (g_execute == NULL || FAILED(ID3D12Resource_GetDevice(back, &IID_ID3D12Device, (void **)&device))) {
        return FALSE;
    }
    queue = queue_of(device);
    if (queue != NULL) {
        ID3D12Device_GetCopyableFootprints(device, texture, 0, 1, 0, &footprint, &rows, &row_bytes, &total);
        buffer = readback_buffer(device, total);
        if (buffer != NULL) {
            if (run_copy(device, queue, back, buffer, &footprint)) {
                range.Begin = 0;
                range.End = (SIZE_T)total;
                if (SUCCEEDED(ID3D12Resource_Map(buffer, 0, &range, &data))) {
                    publish_rows((const BYTE *)data + footprint.Offset, footprint.Footprint.RowPitch,
                                 (UINT)texture->Width, texture->Height, kind, curve);
                    range.End = 0;
                    ID3D12Resource_Unmap(buffer, 0, &range);
                    published = TRUE;
                }
            }
            ID3D12Resource_Release(buffer);
        }
        ID3D12CommandQueue_Release(queue);
    }
    ID3D12Device_Release(device);
    return published;
}

/* The frame of a Direct3D 12 swap chain; FALSE (nothing published) when it is not one. */
static BOOL serve_d3d12(IDXGISwapChain *chain)
{
    IDXGISwapChain3 *chain3 = NULL;
    ID3D12Resource *back = NULL;
    D3D12_RESOURCE_DESC texture;
    PixelKind kind;
    if (FAILED(IDXGISwapChain_QueryInterface(chain, &IID_IDXGISwapChain3, (void **)&chain3))) {
        return FALSE;
    }
    if (FAILED(IDXGISwapChain3_GetBuffer(chain3, IDXGISwapChain3_GetCurrentBackBufferIndex(chain3),
                                         &IID_ID3D12Resource, (void **)&back))) {
        IDXGISwapChain3_Release(chain3);
        return FALSE;
    }
    ID3D12Resource_GetDesc(back, &texture);
    if (!dxgi_kind(texture.Format, &kind) || texture.SampleDesc.Count != 1
        || !ac_fits((LONGLONG)texture.Width, texture.Height)) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_UNSUPPORTED);
    } else if (!read_d3d12(back, &texture, kind, chain_curve(chain, kind))) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_FAILED);
    }
    ID3D12Resource_Release(back);
    IDXGISwapChain3_Release(chain3);
    return TRUE;
}

/* ---- Present ------------------------------------------------------------------------------- */

static void serve_dxgi(IDXGISwapChain *chain)
{
    DXGI_SWAP_CHAIN_DESC description;
    if (FAILED(IDXGISwapChain_GetDesc(chain, &description)) || !ac_wanted(g_header, description.OutputWindow)
        || !ac_claim(g_header)) {
        return;
    }
    EnterCriticalSection(&g_lock);
    if (!serve_d3d11(chain) && !serve_d3d12(chain)) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_NO_API);
    }
    LeaveCriticalSection(&g_lock);
}

static HRESULT STDMETHODCALLTYPE hooked_present(IDXGISwapChain *chain, UINT interval, UINT flags)
{
    serve_dxgi(chain);
    return g_present(chain, interval, flags);
}

static HRESULT STDMETHODCALLTYPE hooked_present1(IDXGISwapChain1 *chain, UINT interval, UINT flags,
                                                 const DXGI_PRESENT_PARAMETERS *parameters)
{
    serve_dxgi((IDXGISwapChain *)chain);
    return g_present1(chain, interval, flags, parameters);
}

static HWND probe_window(void)
{
    WNDCLASSW window_class = {0};
    window_class.lpfnWndProc = DefWindowProcW;
    window_class.hInstance = GetModuleHandleW(NULL);
    window_class.lpszClassName = L"AutoControlFrameHookProbe";
    RegisterClassW(&window_class);
    return CreateWindowExW(0, window_class.lpszClassName, L"", WS_POPUP, 0, 0, 8, 8, NULL, NULL,
                           window_class.hInstance, NULL);
}

/* Make a throwaway swap chain only to find the functions every DXGI swap chain shares. */
static void hook_dxgi(void)
{
    HWND window;
    DXGI_SWAP_CHAIN_DESC description = {0};
    IDXGISwapChain *chain = NULL;
    IDXGISwapChain1 *chain1 = NULL;
    IDXGISwapChain3 *chain3 = NULL;
    ID3D11Device *device = NULL;
    ID3D11DeviceContext *context = NULL;
    HMODULE d3d11;
    CreateD3D11Fn create;
    if (GetModuleHandleW(L"dxgi.dll") == NULL || g_present != NULL) {
        return;                                 /* no Direct3D 10 to 12 yet, or hooked already */
    }
    /* A program on Direct3D 12 alone has no d3d11.dll; it already has DXGI, which d3d11 only adds to. */
    d3d11 = LoadLibraryW(L"d3d11.dll");
    create = d3d11 != NULL ? (CreateD3D11Fn)(void *)GetProcAddress(d3d11, "D3D11CreateDeviceAndSwapChain") : NULL;
    if (create == NULL) {
        return;
    }
    window = probe_window();
    description.BufferCount = 1;
    description.BufferDesc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
    description.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    description.OutputWindow = window;
    description.SampleDesc.Count = 1;
    description.Windowed = TRUE;
    if (SUCCEEDED(create(NULL, D3D_DRIVER_TYPE_WARP, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &description, &chain,
                         &device, NULL, &context))) {
        ac_hook_slot(chain, PRESENT_SLOT, (void *)hooked_present, (void **)&g_present);
        if (SUCCEEDED(IDXGISwapChain_QueryInterface(chain, &IID_IDXGISwapChain1, (void **)&chain1))) {
            ac_hook_slot(chain1, PRESENT1_SLOT, (void *)hooked_present1, (void **)&g_present1);
            IDXGISwapChain1_Release(chain1);
        }
        if (SUCCEEDED(IDXGISwapChain_QueryInterface(chain, &IID_IDXGISwapChain3, (void **)&chain3))) {
            ac_hook_slot(chain3, SET_COLOR_SPACE_SLOT, (void *)hooked_set_color_space, (void **)&g_set_color_space);
            IDXGISwapChain3_Release(chain3);
        }
        IDXGISwapChain_Release(chain);
        ID3D11DeviceContext_Release(context);
        ID3D11Device_Release(device);
    }
    DestroyWindow(window);
}

/* Make a throwaway Direct3D 12 queue only to find ExecuteCommandLists, which every queue shares. */
static void hook_d3d12(void)
{
    HMODULE d3d12 = GetModuleHandleW(L"d3d12.dll");
    CreateDeviceFn create = d3d12 != NULL ? (CreateDeviceFn)(void *)GetProcAddress(d3d12, "D3D12CreateDevice") : NULL;
    ID3D12Device *device = NULL;
    ID3D12CommandQueue *queue = NULL;
    D3D12_COMMAND_QUEUE_DESC description;
    if (create == NULL || g_execute != NULL
        || FAILED(create(NULL, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device, (void **)&device))) {
        return;                                 /* no Direct3D 12 yet, or hooked already */
    }
    ZeroMemory(&description, sizeof(description));
    description.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    if (SUCCEEDED(ID3D12Device_CreateCommandQueue(device, &description, &IID_ID3D12CommandQueue, (void **)&queue))) {
        ac_hook_slot(queue, EXECUTE_SLOT, (void *)hooked_execute, (void **)&g_execute);
        ID3D12CommandQueue_Release(queue);
    }
    ID3D12Device_Release(device);
}

/* ---- set up -------------------------------------------------------------------------------- */

static HANDLE g_module_loaded;              /* set when a module loads: hook it outside the loader lock */

static void hook_all(void)
{
    hook_pixel_format();
    hook_gl();
    hook_d3d9();
    hook_dxgi();
    hook_d3d12();
}

static BOOL gpu_module(const LoaderString *name)
{
    static const wchar_t *const modules[] = {L"opengl32.dll", L"d3d9.dll", L"dxgi.dll", L"d3d11.dll", L"d3d12.dll"};
    size_t index;
    for (index = 0; index < sizeof(modules) / sizeof(modules[0]); index++) {
        if (CompareStringOrdinal(name->buffer, name->length / sizeof(wchar_t), modules[index], -1, TRUE) == CSTR_EQUAL) {
            return TRUE;
        }
    }
    return FALSE;
}

/* Called under the loader lock: the module's own imports are pointed at the wrappers (portable backend)
   and the load is noted for the hooking thread. Direct3DCreate9 alone is wrapped here and now, before the
   program that loads d3d9.dll can call it (a plain Direct3D 9 program on a desktop not on show needs its
   answer from the first call): the module is mapped and has run no code. */
static VOID CALLBACK on_module(ULONG reason, const LoadedModule *module, PVOID context)
{
    (void)context;
    if (reason != LDR_DLL_LOADED || module == NULL || module->base_name == NULL) {
        return;
    }
    ac_hooks_module_loaded((HMODULE)module->base);
    if (!gpu_module(module->base_name)) {
        SetEvent(g_module_loaded);              /* what could not be hooked yet is tried again */
        return;
    }
    if (CompareStringOrdinal(module->base_name->buffer, module->base_name->length / sizeof(wchar_t), L"d3d9.dll", -1,
                             TRUE) == CSTR_EQUAL) {
        hook_d3d9_upgrade((HMODULE)module->base);
    }
    SetEvent(g_module_loaded);
}

static DWORD WINAPI start(LPVOID unused)
{
    HMODULE ntdll = GetModuleHandleW(L"ntdll.dll");
    RegisterNotificationFn subscribe = ntdll != NULL
        ? (RegisterNotificationFn)(void *)GetProcAddress(ntdll, "LdrRegisterDllNotification") : NULL;
    PVOID cookie = NULL;
    (void)unused;
    g_header = ac_open_section();
    if (g_header == NULL || !ac_hooks_start()) {
        return 1;                               /* AutoControl makes the section before loading us */
    }
    g_module_loaded = CreateEventW(NULL, FALSE, FALSE, NULL);
    if (subscribe != NULL && g_module_loaded != NULL) {
        subscribe(0, on_module, NULL, &cookie);
        ac_hooks_module_loaded(NULL);           /* what loaded since ac_hooks_start, unannounced */
    }
    hook_all();
    MemoryBarrier();
    g_header->magic = HOOK_MAGIC;               /* ready: AutoControl waits for this */
    while (g_module_loaded != NULL && WaitForSingleObject(g_module_loaded, INFINITE) == WAIT_OBJECT_0) {
        hook_all();                             /* a GPU module came later: hook what it brought */
    }
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved)
{
    HANDLE thread;
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(instance);
        InitializeCriticalSection(&g_lock);
        /* Hooking takes the loader lock's friends (module lists, D3D): never under the loader lock. */
        thread = CreateThread(NULL, 0, start, NULL, 0, NULL);
        if (thread != NULL) {
            CloseHandle(thread);
        }
    }
    return TRUE;
}
