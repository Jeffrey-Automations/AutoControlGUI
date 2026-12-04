/*
 * ac_frame_d3d9.c - the frame hook's Direct3D 9 part.
 *
 * IDirect3DDevice9::Present, IDirect3DDevice9Ex::PresentEx and IDirect3DSwapChain9::Present are wrapped
 * (found on a throwaway device, made only when the program has d3d9.dll loaded). Before the program's
 * present, the back buffer is resolved if it is multisampled (StretchRect into a plain render target),
 * copied into system memory (GetRenderTargetData) and published. None of it changes the device's state.
 *
 * A plain Direct3D 9 program on a desktop that is not on show is given 9Ex devices: ac_frame_d3d9ex.c.
 */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <d3d9.h>
#include "ac_hook.h"
#include "ac_frame_hook.h"

#define DEVICE_PRESENT_SLOT 17              /* IDirect3DDevice9::Present */
#define DEVICE_PRESENT_EX_SLOT 121          /* IDirect3DDevice9Ex::PresentEx */
#define CHAIN_PRESENT_SLOT 3                /* IDirect3DSwapChain9::Present */

typedef HRESULT (STDMETHODCALLTYPE *DevicePresentFn)(IDirect3DDevice9 *, const RECT *, const RECT *, HWND,
                                                     const RGNDATA *);
typedef HRESULT (STDMETHODCALLTYPE *DevicePresentExFn)(IDirect3DDevice9Ex *, const RECT *, const RECT *, HWND,
                                                       const RGNDATA *, DWORD);
typedef HRESULT (STDMETHODCALLTYPE *ChainPresentFn)(IDirect3DSwapChain9 *, const RECT *, const RECT *, HWND,
                                                    const RGNDATA *, DWORD);
typedef HRESULT (WINAPI *CreateExFn)(UINT, IDirect3D9Ex **);

/* A plain and an Ex device (and their swap chains) may be different classes with Present functions of
   their own: each function gets a wrapper and a trampoline of its own. */
static DevicePresentFn g_device_present[2];
static void *g_device_present_target[2];
static DevicePresentExFn g_device_present_ex;
static ChainPresentFn g_chain_present[2];
static void *g_chain_present_target[2];

/* A plain device made 9Ex where its desktop is not on show answers Present as a plain one would. */
HRESULT d3d9_present_result(IDirect3DDevice9 *device, HRESULT result);

static BOOL d3d9_kind(D3DFORMAT format, PixelKind *kind)
{
    switch (format) {
    case D3DFMT_A8R8G8B8:
    case D3DFMT_X8R8G8B8:
        *kind = PIXELS_BGRA8;
        return TRUE;
    case D3DFMT_A8B8G8R8:
    case D3DFMT_X8B8G8R8:
        *kind = PIXELS_RGBA8;
        return TRUE;
    case D3DFMT_A2B10G10R10:
        *kind = PIXELS_RGB10A2;
        return TRUE;
    case D3DFMT_A2R10G10B10:
        *kind = PIXELS_BGR10A2;
        return TRUE;
    case D3DFMT_A16B16G16R16F:
        *kind = PIXELS_RGBA16F;
        return TRUE;
    default:
        return FALSE;
    }
}

/* The window a swap chain presents to: the one named for this present, else its device window. */
static HWND chain_window(IDirect3DSwapChain9 *chain, HWND override)
{
    D3DPRESENT_PARAMETERS parameters;
    IDirect3DDevice9 *device = NULL;
    D3DDEVICE_CREATION_PARAMETERS creation;
    HWND window = NULL;
    if (override != NULL) {
        return override;
    }
    if (SUCCEEDED(IDirect3DSwapChain9_GetPresentParameters(chain, &parameters))) {
        window = parameters.hDeviceWindow;
    }
    if (window == NULL && SUCCEEDED(IDirect3DSwapChain9_GetDevice(chain, &device))) {
        if (SUCCEEDED(IDirect3DDevice9_GetCreationParameters(device, &creation))) {
            window = creation.hFocusWindow;
        }
        IDirect3DDevice9_Release(device);
    }
    return window;
}

/* A surface with the back buffer's pixels that GetRenderTargetData can read: the back buffer itself, or a
   resolved copy of a multisampled one. The caller releases it. */
static IDirect3DSurface9 *resolved(IDirect3DDevice9 *device, IDirect3DSurface9 *back, const D3DSURFACE_DESC *desc)
{
    IDirect3DSurface9 *plain = NULL;
    if (desc->MultiSampleType == D3DMULTISAMPLE_NONE) {
        IDirect3DSurface9_AddRef(back);
        return back;
    }
    if (FAILED(IDirect3DDevice9_CreateRenderTarget(device, desc->Width, desc->Height, desc->Format,
                                                   D3DMULTISAMPLE_NONE, 0, FALSE, &plain, NULL))) {
        return NULL;
    }
    if (FAILED(IDirect3DDevice9_StretchRect(device, back, NULL, plain, NULL, D3DTEXF_NONE))) {
        IDirect3DSurface9_Release(plain);
        return NULL;
    }
    return plain;
}

/* Copy and publish one back buffer; the request is already claimed. */
static void publish_back_buffer(IDirect3DDevice9 *device, IDirect3DSurface9 *back)
{
    D3DSURFACE_DESC desc;
    PixelKind kind;
    IDirect3DSurface9 *source, *memory = NULL;
    D3DLOCKED_RECT locked;
    BOOL published = FALSE;
    if (FAILED(IDirect3DSurface9_GetDesc(back, &desc)) || !d3d9_kind(desc.Format, &kind)
        || !ac_fits(desc.Width, desc.Height)) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_UNSUPPORTED);
        return;
    }
    source = resolved(device, back, &desc);
    if (source != NULL
        && SUCCEEDED(IDirect3DDevice9_CreateOffscreenPlainSurface(device, desc.Width, desc.Height, desc.Format,
                                                                  D3DPOOL_SYSTEMMEM, &memory, NULL))
        && SUCCEEDED(IDirect3DDevice9_GetRenderTargetData(device, source, memory))
        && SUCCEEDED(IDirect3DSurface9_LockRect(memory, &locked, NULL, D3DLOCK_READONLY))) {
        publish_rows((const BYTE *)locked.pBits, (SIZE_T)locked.Pitch, desc.Width, desc.Height, kind,
                     kind == PIXELS_RGBA16F ? CURVE_LINEAR : CURVE_SDR);
        IDirect3DSurface9_UnlockRect(memory);
        published = TRUE;
    }
    if (!published) {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_FAILED);
    }
    if (memory != NULL) {
        IDirect3DSurface9_Release(memory);
    }
    if (source != NULL) {
        IDirect3DSurface9_Release(source);
    }
}

static void serve_chain(IDirect3DSwapChain9 *chain, HWND override)
{
    IDirect3DDevice9 *device = NULL;
    IDirect3DSurface9 *back = NULL;
    if (!ac_wanted(g_header, chain_window(chain, override)) || !ac_claim(g_header)) {
        return;
    }
    EnterCriticalSection(&g_lock);
    if (SUCCEEDED(IDirect3DSwapChain9_GetDevice(chain, &device))
        && SUCCEEDED(IDirect3DSwapChain9_GetBackBuffer(chain, 0, D3DBACKBUFFER_TYPE_MONO, &back))) {
        publish_back_buffer(device, back);
    } else {
        ac_publish(g_header, 0, 0, 0, 0, STATUS_FAILED);
    }
    if (back != NULL) {
        IDirect3DSurface9_Release(back);
    }
    if (device != NULL) {
        IDirect3DDevice9_Release(device);
    }
    LeaveCriticalSection(&g_lock);
}

static void serve_device(IDirect3DDevice9 *device, HWND override)
{
    IDirect3DSwapChain9 *chain = NULL;
    if (g_header == NULL || g_header->request == g_header->served) {
        return;                                 /* nothing asked: no calls into the device at all */
    }
    if (SUCCEEDED(IDirect3DDevice9_GetSwapChain(device, 0, &chain))) {
        serve_chain(chain, override);
        IDirect3DSwapChain9_Release(chain);
    }
}

static HRESULT STDMETHODCALLTYPE hooked_device_present_0(IDirect3DDevice9 *device, const RECT *source,
                                                         const RECT *target, HWND window, const RGNDATA *dirty)
{
    serve_device(device, window);
    return d3d9_present_result(device, g_device_present[0](device, source, target, window, dirty));
}

static HRESULT STDMETHODCALLTYPE hooked_device_present_1(IDirect3DDevice9 *device, const RECT *source,
                                                         const RECT *target, HWND window, const RGNDATA *dirty)
{
    serve_device(device, window);
    return d3d9_present_result(device, g_device_present[1](device, source, target, window, dirty));
}

static HRESULT STDMETHODCALLTYPE hooked_device_present_ex(IDirect3DDevice9Ex *device, const RECT *source,
                                                          const RECT *target, HWND window, const RGNDATA *dirty,
                                                          DWORD flags)
{
    serve_device((IDirect3DDevice9 *)device, window);
    return g_device_present_ex(device, source, target, window, dirty, flags);
}

static void serve_presented_chain(IDirect3DSwapChain9 *chain, HWND window)
{
    if (g_header != NULL && g_header->request != g_header->served) {
        serve_chain(chain, window);
    }
}

static HRESULT STDMETHODCALLTYPE hooked_chain_present_0(IDirect3DSwapChain9 *chain, const RECT *source,
                                                        const RECT *target, HWND window, const RGNDATA *dirty,
                                                        DWORD flags)
{
    serve_presented_chain(chain, window);
    return g_chain_present[0](chain, source, target, window, dirty, flags);
}

static HRESULT STDMETHODCALLTYPE hooked_chain_present_1(IDirect3DSwapChain9 *chain, const RECT *source,
                                                        const RECT *target, HWND window, const RGNDATA *dirty,
                                                        DWORD flags)
{
    serve_presented_chain(chain, window);
    return g_chain_present[1](chain, source, target, window, dirty, flags);
}

/* Wrap the function in an object's virtual table slot with the wrapper of the two that has it (or the first
   free one). Objects of one class may have tables of their own (a Direct3D 9 device made with other
   flags has another): the portable backend replaces the slot of each table it is given. */
void d3d9_hook_twice(void *object, int slot, void *const detours[2], void *targets[2], void **originals[2])
{
    void *target = (*(void ***)object)[slot];
    int index;
    for (index = 0; index < 2; index++) {
        if (detours[index] == target) {
            return;                             /* this table is wrapped already */
        }
        if (targets[index] == target) {
            ac_hook_slot(object, slot, detours[index], originals[index]);
            return;                             /* the function is: wrap this table's slot too */
        }
        if (targets[index] == NULL) {
            if (ac_hook_slot(object, slot, detours[index], originals[index])) {
                targets[index] = target;
            }
            return;
        }
    }
}

static void hook_device(IDirect3DDevice9 *device, BOOL extended)
{
    static void *const device_detours[2] = {(void *)hooked_device_present_0, (void *)hooked_device_present_1};
    static void *const chain_detours[2] = {(void *)hooked_chain_present_0, (void *)hooked_chain_present_1};
    void **device_originals[2] = {(void **)&g_device_present[0], (void **)&g_device_present[1]};
    void **chain_originals[2] = {(void **)&g_chain_present[0], (void **)&g_chain_present[1]};
    IDirect3DSwapChain9 *chain = NULL;
    d3d9_hook_twice(device, DEVICE_PRESENT_SLOT, device_detours, g_device_present_target, device_originals);
    if (extended) {
        ac_hook_slot(device, DEVICE_PRESENT_EX_SLOT, (void *)hooked_device_present_ex, (void **)&g_device_present_ex);
    }
    if (SUCCEEDED(IDirect3DDevice9_GetSwapChain(device, 0, &chain))) {
        d3d9_hook_twice(chain, CHAIN_PRESENT_SLOT, chain_detours, g_chain_present_target, chain_originals);
        IDirect3DSwapChain9_Release(chain);
    }
}

void d3d9_device_made(IDirect3DDevice9 *device)
{
    IDirect3DDevice9Ex *extended = NULL;
    BOOL is_extended = SUCCEEDED(IDirect3DDevice9_QueryInterface(device, &IID_IDirect3DDevice9Ex, (void **)&extended));
    if (is_extended) {
        IDirect3DDevice9Ex_Release(extended);
    }
    hook_device(device, is_extended);
}

void hook_d3d9(void)
{
    HMODULE d3d9 = GetModuleHandleW(L"d3d9.dll");
    CreateExFn create_ex = d3d9 != NULL ? (CreateExFn)(void *)GetProcAddress(d3d9, "Direct3DCreate9Ex") : NULL;
    IDirect3D9Ex *direct3d = NULL;
    IDirect3DDevice9Ex *device = NULL;
    D3DPRESENT_PARAMETERS parameters;
    HWND window;
    WNDCLASSW window_class = {0};
    static BOOL hooked;
    hook_d3d9_upgrade(d3d9);
    if (hooked || create_ex == NULL || FAILED(create_ex(D3D_SDK_VERSION, &direct3d))) {
        return;                                 /* no Direct3D 9 yet, or hooked already */
    }
    hooked = TRUE;
    window_class.lpfnWndProc = DefWindowProcW;
    window_class.hInstance = GetModuleHandleW(NULL);
    window_class.lpszClassName = L"AutoControlFrameHookProbe9";
    RegisterClassW(&window_class);
    window = CreateWindowExW(0, window_class.lpszClassName, L"", WS_POPUP, 0, 0, 8, 8, NULL, NULL,
                             window_class.hInstance, NULL);
    ZeroMemory(&parameters, sizeof(parameters));
    parameters.Windowed = TRUE;
    parameters.SwapEffect = D3DSWAPEFFECT_DISCARD;
    parameters.hDeviceWindow = window;
    parameters.BackBufferFormat = D3DFMT_UNKNOWN;
    if (SUCCEEDED(IDirect3D9Ex_CreateDeviceEx(direct3d, D3DADAPTER_DEFAULT, D3DDEVTYPE_HAL, window,
                                              D3DCREATE_SOFTWARE_VERTEXPROCESSING | D3DCREATE_MULTITHREADED,
                                              &parameters, NULL, &device))) {
        hook_device((IDirect3DDevice9 *)device, TRUE);
        IDirect3DDevice9Ex_Release(device);
    }
    {
        /* A plain device is another class with its own Present. */
        IDirect3DDevice9 *plain = NULL;
        if (SUCCEEDED(IDirect3D9Ex_CreateDevice(direct3d, D3DADAPTER_DEFAULT, D3DDEVTYPE_HAL, window,
                                                D3DCREATE_SOFTWARE_VERTEXPROCESSING | D3DCREATE_MULTITHREADED,
                                                &parameters, &plain))) {
            hook_device(plain, FALSE);
            IDirect3DDevice9_Release(plain);
        }
    }
    IDirect3D9Ex_Release(direct3d);
    DestroyWindow(window);
}
