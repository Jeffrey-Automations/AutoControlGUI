/*
 * ac_frame_hook.c - read a GPU-drawn window's frame from inside the program that draws it.
 *
 * AutoControl loads this library into a program it launched itself on a background desktop, and only
 * when the picture Windows composes is blank: a window created while the session is locked, or one on
 * a hidden desktop, is never composed, yet the program keeps drawing. The library copies one frame
 * when asked, just before the program hands it to Windows:
 *
 *   OpenGL     SwapBuffers and wglSwapBuffers are wrapped, and the back buffer is read with glReadPixels
 *              (the program's read framebuffer, pack buffer and pack state are put back after);
 *   Direct3D11 the DXGI swap chain's Present and Present1 are wrapped, and the back buffer is copied
 *              through a staging texture.
 *
 * The wrappers are inline hooks (MinHook, vendored unmodified in minhook/, BSD 2-clause), so every
 * caller is caught: one that found the function through GetProcAddress as much as one that imports it.
 *
 * Nothing is copied unless AutoControl asked for a frame, so a program pays nothing otherwise. The
 * request and the frame travel through a section named Local\AutoControlFrameHook_<pid>: a header the
 * caller writes a request number and a window into, and the pixels after it.
 */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <GL/gl.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include "minhook/include/MinHook.h"

#define HOOK_MAGIC 0x4B484641L              /* "AFHK" */
#define HEADER_BYTES 64
#define MAX_PIXEL_BYTES (4096L * 4096L * 4L) /* 64 MB: a 4096 x 4096 frame */
#define FORMAT_BGRA 1
#define FORMAT_RGBA 2
#define GL_BGRA_EXT_VALUE 0x80E1
#define GL_READ_FRAMEBUFFER_VALUE 0x8CA8
#define GL_READ_FRAMEBUFFER_BINDING_VALUE 0x8CAA
#define GL_PIXEL_PACK_BUFFER_VALUE 0x88EB
#define GL_PIXEL_PACK_BUFFER_BINDING_VALUE 0x88ED
#define PRESENT_SLOT 8
#define PRESENT1_SLOT 22

typedef struct {
    volatile LONG magic;
    volatile LONG request;       /* written by AutoControl: ask for one more frame */
    volatile LONG served;        /* written here: the request a frame was copied for */
    volatile LONG window;        /* written by AutoControl: the top-level window wanted */
    volatile LONG width, height, stride, format, bottom_up, status;
    LONG reserved[6];
} FrameHeader;

typedef BOOL (WINAPI *SwapFn)(HDC);
typedef void (APIENTRY *BindFn)(GLenum, GLuint);
typedef HRESULT (STDMETHODCALLTYPE *PresentFn)(IDXGISwapChain *, UINT, UINT);
typedef HRESULT (STDMETHODCALLTYPE *Present1Fn)(IDXGISwapChain1 *, UINT, UINT, const DXGI_PRESENT_PARAMETERS *);

static FrameHeader *g_header;
static BYTE *g_pixels;
static SwapFn g_gdi_swap, g_wgl_swap;
static PresentFn g_present;
static Present1Fn g_present1;
static CRITICAL_SECTION g_lock;

static BOOL wanted(HWND window)
{
    if (g_header == NULL || g_header->request == g_header->served || window == NULL) {
        return FALSE;
    }
    return (LONG)(LONG_PTR)GetAncestor(window, GA_ROOT) == g_header->window || g_header->window == 0;
}

static void publish(LONG width, LONG height, LONG stride, LONG format, LONG bottom_up, LONG status)
{
    g_header->width = width;
    g_header->height = height;
    g_header->stride = stride;
    g_header->format = format;
    g_header->bottom_up = bottom_up;
    g_header->status = status;
    MemoryBarrier();
    g_header->served = g_header->request;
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
    if (!wanted(window) || wglGetCurrentContext() == NULL || !GetClientRect(window, &client)) {
        return;
    }
    width = client.right - client.left;
    height = client.bottom - client.top;
    EnterCriticalSection(&g_lock);
    if (width <= 0 || height <= 0 || (LONGLONG)width * height * 4 > MAX_PIXEL_BYTES) {
        publish(0, 0, 0, 0, 0, 2);
    } else {
        gl_take_over(&state);
        glReadPixels(0, 0, width, height, GL_BGRA_EXT_VALUE, GL_UNSIGNED_BYTE, g_pixels);
        gl_give_back(&state);
        publish(width, height, width * 4, FORMAT_BGRA, 1, 0);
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

/* A hook on one exported function; FALSE when the module or the function is missing. */
static BOOL hook_export(const wchar_t *module_name, const char *function, void *detour, void **original)
{
    HMODULE module = LoadLibraryW(module_name);
    void *target = module != NULL ? (void *)GetProcAddress(module, function) : NULL;
    return target != NULL && MH_CreateHook(target, detour, original) == MH_OK;
}

/* gdi32's SwapBuffers calls opengl32's wglSwapBuffers: a frame is served once, by whichever runs first. */
static void hook_gl(void)
{
    hook_export(L"gdi32.dll", "SwapBuffers", (void *)hooked_gdi_swap, (void **)&g_gdi_swap);
    hook_export(L"opengl32.dll", "wglSwapBuffers", (void *)hooked_wgl_swap, (void **)&g_wgl_swap);
}

/* ---- Direct3D 11 --------------------------------------------------------------------------- */

static LONG dxgi_format(DXGI_FORMAT format)
{
    switch (format) {
    case DXGI_FORMAT_B8G8R8A8_UNORM:
    case DXGI_FORMAT_B8G8R8A8_UNORM_SRGB:
    case DXGI_FORMAT_B8G8R8X8_UNORM:
        return FORMAT_BGRA;
    case DXGI_FORMAT_R8G8B8A8_UNORM:
    case DXGI_FORMAT_R8G8B8A8_UNORM_SRGB:
        return FORMAT_RGBA;
    default:
        return 0;
    }
}

static void copy_mapped(const D3D11_MAPPED_SUBRESOURCE *mapped, UINT width, UINT height)
{
    UINT row;
    for (row = 0; row < height; row++) {
        CopyMemory(g_pixels + (SIZE_T)row * width * 4, (BYTE *)mapped->pData + (SIZE_T)row * mapped->RowPitch,
                   (SIZE_T)width * 4);
    }
}

static void serve_dxgi(IDXGISwapChain *chain)
{
    DXGI_SWAP_CHAIN_DESC description;
    ID3D11Texture2D *back = NULL, *staging = NULL;
    ID3D11Device *device = NULL;
    ID3D11DeviceContext *context = NULL;
    D3D11_TEXTURE2D_DESC texture;
    D3D11_MAPPED_SUBRESOURCE mapped;
    LONG format;
    if (FAILED(IDXGISwapChain_GetDesc(chain, &description)) || !wanted(description.OutputWindow)) {
        return;
    }
    if (FAILED(IDXGISwapChain_GetBuffer(chain, 0, &IID_ID3D11Texture2D, (void **)&back))) {
        return;                                 /* Direct3D 12 or another API: not served */
    }
    ID3D11Texture2D_GetDesc(back, &texture);
    format = dxgi_format(texture.Format);
    EnterCriticalSection(&g_lock);
    if (format == 0 || texture.SampleDesc.Count != 1
        || (LONGLONG)texture.Width * texture.Height * 4 > MAX_PIXEL_BYTES) {
        publish(0, 0, 0, 0, 0, 2);
    } else {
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
            if (SUCCEEDED(ID3D11DeviceContext_Map(context, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0,
                                                  &mapped))) {
                copy_mapped(&mapped, texture.Width, texture.Height);
                ID3D11DeviceContext_Unmap(context, (ID3D11Resource *)staging, 0);
                publish((LONG)texture.Width, (LONG)texture.Height, (LONG)texture.Width * 4, format, 0, 0);
            }
            ID3D11Texture2D_Release(staging);
        }
        ID3D11DeviceContext_Release(context);
        ID3D11Device_Release(device);
    }
    LeaveCriticalSection(&g_lock);
    ID3D11Texture2D_Release(back);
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

/* Make a throwaway swap chain only to find the Present functions every DXGI swap chain shares. */
static void hook_dxgi(void)
{
    WNDCLASSW window_class = {0};
    HWND window;
    DXGI_SWAP_CHAIN_DESC description = {0};
    IDXGISwapChain *chain = NULL;
    IDXGISwapChain1 *chain1 = NULL;
    ID3D11Device *device = NULL;
    ID3D11DeviceContext *context = NULL;
    if (GetModuleHandleW(L"dxgi.dll") == NULL) {
        return;                                 /* the program draws no Direct3D */
    }
    window_class.lpfnWndProc = DefWindowProcW;
    window_class.hInstance = GetModuleHandleW(NULL);
    window_class.lpszClassName = L"AutoControlFrameHookProbe";
    RegisterClassW(&window_class);
    window = CreateWindowExW(0, window_class.lpszClassName, L"", WS_POPUP, 0, 0, 8, 8, NULL, NULL,
                             window_class.hInstance, NULL);
    description.BufferCount = 1;
    description.BufferDesc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
    description.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    description.OutputWindow = window;
    description.SampleDesc.Count = 1;
    description.Windowed = TRUE;
    if (SUCCEEDED(D3D11CreateDeviceAndSwapChain(NULL, D3D_DRIVER_TYPE_WARP, NULL, 0, NULL, 0, D3D11_SDK_VERSION,
                                                &description, &chain, &device, NULL, &context))) {
        MH_CreateHook((*(void ***)chain)[PRESENT_SLOT], (void *)hooked_present, (void **)&g_present);
        if (SUCCEEDED(IDXGISwapChain_QueryInterface(chain, &IID_IDXGISwapChain1, (void **)&chain1))) {
            MH_CreateHook((*(void ***)chain1)[PRESENT1_SLOT], (void *)hooked_present1, (void **)&g_present1);
            IDXGISwapChain1_Release(chain1);
        }
        IDXGISwapChain_Release(chain);
        ID3D11DeviceContext_Release(context);
        ID3D11Device_Release(device);
    }
    DestroyWindow(window);
}

/* ---- set up -------------------------------------------------------------------------------- */

static DWORD WINAPI start(LPVOID unused)
{
    wchar_t name[64];
    HANDLE section;
    BYTE *view;
    (void)unused;
    wsprintfW(name, L"Local\\AutoControlFrameHook_%lu", GetCurrentProcessId());
    section = OpenFileMappingW(FILE_MAP_READ | FILE_MAP_WRITE, FALSE, name);
    if (section == NULL) {
        return 1;                               /* AutoControl makes the section before loading us */
    }
    view = (BYTE *)MapViewOfFile(section, FILE_MAP_READ | FILE_MAP_WRITE, 0, 0, 0);
    if (view == NULL) {
        return 1;
    }
    g_pixels = view + HEADER_BYTES;
    g_header = (FrameHeader *)view;
    if (MH_Initialize() != MH_OK) {
        return 1;
    }
    hook_gl();
    hook_dxgi();
    if (MH_EnableHook(MH_ALL_HOOKS) != MH_OK) {
        return 1;
    }
    MemoryBarrier();
    g_header->magic = HOOK_MAGIC;               /* ready: AutoControl waits for this */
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
