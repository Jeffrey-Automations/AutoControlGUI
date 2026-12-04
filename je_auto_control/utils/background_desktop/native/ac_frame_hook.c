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
 *   Direct3D 11 the DXGI swap chain's Present and Present1 are wrapped, and the back buffer is copied
 *               through a staging texture;
 *   Direct3D 12 the same Present wrappers copy the current back buffer into a readback buffer on the
 *               program's own direct queue (remembered by wrapping ExecuteCommandLists), so the copy
 *               runs after what the program drew, and wait for it with a fence.
 *
 * Vulkan has a layer of its own (ac_vk_layer.c). The wrappers are inline hooks (MinHook, vendored
 * unmodified in minhook/, BSD 2-clause), so every caller is caught: one that found the function
 * through GetProcAddress as much as one that imports it.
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
#include <dxgi1_4.h>
#include "minhook/include/MinHook.h"
#include "ac_frame_shared.h"

#define GL_BGRA_EXT_VALUE 0x80E1
#define GL_READ_FRAMEBUFFER_VALUE 0x8CA8
#define GL_READ_FRAMEBUFFER_BINDING_VALUE 0x8CAA
#define GL_PIXEL_PACK_BUFFER_VALUE 0x88EB
#define GL_PIXEL_PACK_BUFFER_BINDING_VALUE 0x88ED
#define PRESENT_SLOT 8                      /* IDXGISwapChain::Present */
#define PRESENT1_SLOT 22                    /* IDXGISwapChain1::Present1 */
#define EXECUTE_SLOT 10                     /* ID3D12CommandQueue::ExecuteCommandLists */
#define COPY_WAIT_MS 2000

typedef BOOL (WINAPI *SwapFn)(HDC);
typedef void (APIENTRY *BindFn)(GLenum, GLuint);
typedef HRESULT (STDMETHODCALLTYPE *PresentFn)(IDXGISwapChain *, UINT, UINT);
typedef HRESULT (STDMETHODCALLTYPE *Present1Fn)(IDXGISwapChain1 *, UINT, UINT, const DXGI_PRESENT_PARAMETERS *);
typedef void (STDMETHODCALLTYPE *ExecuteFn)(ID3D12CommandQueue *, UINT, ID3D12CommandList *const *);
typedef HRESULT (WINAPI *CreateDeviceFn)(IUnknown *, D3D_FEATURE_LEVEL, REFIID, void **);

static FrameHeader *g_header;
static SwapFn g_gdi_swap, g_wgl_swap;
static PresentFn g_present;
static Present1Fn g_present1;
static ExecuteFn g_execute;
static ID3D12CommandQueue *g_queue;         /* the last direct queue that ran the program's work (held) */
static SRWLOCK g_queue_lock = SRWLOCK_INIT;
static CRITICAL_SECTION g_lock;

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

/* ---- DXGI formats and rows ----------------------------------------------------------------- */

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

static void copy_rows(const BYTE *source, SIZE_T pitch, UINT width, UINT height)
{
    UINT row;
    for (row = 0; row < height; row++) {
        CopyMemory(ac_pixels(g_header) + (SIZE_T)row * width * 4, source + (SIZE_T)row * pitch, (SIZE_T)width * 4);
    }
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
    LONG format, status = STATUS_FAILED;
    if (FAILED(IDXGISwapChain_GetBuffer(chain, 0, &IID_ID3D11Texture2D, (void **)&back))) {
        return FALSE;
    }
    ID3D11Texture2D_GetDesc(back, &texture);
    format = dxgi_format(texture.Format);
    if (format == 0 || texture.SampleDesc.Count != 1 || !ac_fits(texture.Width, texture.Height)) {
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
            copy_rows((const BYTE *)mapped.pData, mapped.RowPitch, texture.Width, texture.Height);
            ID3D11DeviceContext_Unmap(context, (ID3D11Resource *)staging, 0);
            status = STATUS_OK;
        }
        ID3D11Texture2D_Release(staging);
    }
    ac_publish(g_header, status == STATUS_OK ? (LONG)texture.Width : 0,
               status == STATUS_OK ? (LONG)texture.Height : 0, format, 0, status);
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

static LONG read_d3d12(ID3D12Resource *back, const D3D12_RESOURCE_DESC *texture)
{
    ID3D12Device *device = NULL;
    ID3D12CommandQueue *queue;
    ID3D12Resource *buffer;
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint;
    UINT rows;
    UINT64 row_bytes, total;
    D3D12_RANGE range;
    void *data;
    LONG status = STATUS_FAILED;
    if (g_execute == NULL || FAILED(ID3D12Resource_GetDevice(back, &IID_ID3D12Device, (void **)&device))) {
        return STATUS_FAILED;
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
                    copy_rows((const BYTE *)data + footprint.Offset, footprint.Footprint.RowPitch,
                              (UINT)texture->Width, texture->Height);
                    range.End = 0;
                    ID3D12Resource_Unmap(buffer, 0, &range);
                    status = STATUS_OK;
                }
            }
            ID3D12Resource_Release(buffer);
        }
        ID3D12CommandQueue_Release(queue);
    }
    ID3D12Device_Release(device);
    return status;
}

/* The frame of a Direct3D 12 swap chain; FALSE (nothing published) when it is not one. */
static BOOL serve_d3d12(IDXGISwapChain *chain)
{
    IDXGISwapChain3 *chain3 = NULL;
    ID3D12Resource *back = NULL;
    D3D12_RESOURCE_DESC texture;
    LONG format, status;
    if (FAILED(IDXGISwapChain_QueryInterface(chain, &IID_IDXGISwapChain3, (void **)&chain3))) {
        return FALSE;
    }
    if (FAILED(IDXGISwapChain3_GetBuffer(chain3, IDXGISwapChain3_GetCurrentBackBufferIndex(chain3),
                                         &IID_ID3D12Resource, (void **)&back))) {
        IDXGISwapChain3_Release(chain3);
        return FALSE;
    }
    ID3D12Resource_GetDesc(back, &texture);
    format = dxgi_format(texture.Format);
    if (format == 0 || texture.SampleDesc.Count != 1 || !ac_fits((LONGLONG)texture.Width, texture.Height)) {
        status = STATUS_UNSUPPORTED;
    } else {
        status = read_d3d12(back, &texture);
    }
    ac_publish(g_header, status == STATUS_OK ? (LONG)texture.Width : 0, status == STATUS_OK ? (LONG)texture.Height : 0,
               format, 0, status);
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

/* Make a throwaway Direct3D 12 queue only to find ExecuteCommandLists, which every queue shares. */
static void hook_d3d12(void)
{
    HMODULE d3d12 = GetModuleHandleW(L"d3d12.dll");
    CreateDeviceFn create = d3d12 != NULL ? (CreateDeviceFn)(void *)GetProcAddress(d3d12, "D3D12CreateDevice") : NULL;
    ID3D12Device *device = NULL;
    ID3D12CommandQueue *queue = NULL;
    D3D12_COMMAND_QUEUE_DESC description;
    if (create == NULL || FAILED(create(NULL, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device, (void **)&device))) {
        return;                                 /* the program draws no Direct3D 12 */
    }
    ZeroMemory(&description, sizeof(description));
    description.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    if (SUCCEEDED(ID3D12Device_CreateCommandQueue(device, &description, &IID_ID3D12CommandQueue, (void **)&queue))) {
        MH_CreateHook((*(void ***)queue)[EXECUTE_SLOT], (void *)hooked_execute, (void **)&g_execute);
        ID3D12CommandQueue_Release(queue);
    }
    ID3D12Device_Release(device);
}

/* ---- set up -------------------------------------------------------------------------------- */

static DWORD WINAPI start(LPVOID unused)
{
    (void)unused;
    g_header = ac_open_section();
    if (g_header == NULL || MH_Initialize() != MH_OK) {
        return 1;                               /* AutoControl makes the section before loading us */
    }
    hook_gl();
    hook_dxgi();
    hook_d3d12();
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
