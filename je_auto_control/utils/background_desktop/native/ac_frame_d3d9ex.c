/*
 * ac_frame_d3d9ex.c - a plain Direct3D 9 program made to run on a desktop that is not on show.
 *
 * A plain Direct3D 9 device (not 9Ex) lives by the old lost-device rules: on a desktop that is not the
 * one on show the kernel reports the desktop switched, CreateDevice fails (D3DERR_INVALIDCALL) and,
 * past that, every Present loses the device. A 9Ex device has no such rule and runs there. So where the
 * program's desktop is not the input desktop (a hidden desktop, a locked session), Direct3DCreate9 is
 * answered with a Direct3DCreate9Ex object, which every plain call accepts; its devices are 9Ex devices.
 *
 * What a 9Ex device does differently, made to look as a plain device's would:
 *   - it refuses D3DPOOL_MANAGED: a managed texture, volume or cube texture is made in the default pool
 *     with D3DUSAGE_DYNAMIC, so the program can still lock and write it (else in the default pool as it
 *     is), a managed vertex or index buffer in the default pool (lockable there);
 *   - its Present answers S_PRESENT_OCCLUDED for a window nobody sees: S_OK is returned instead.
 * A 9Ex device keeps default-pool resources through Reset, so managed resources made there survive it as
 * they would have. Nothing changes for a program whose desktop is on show.
 *
 * Every Direct3D 9 object the program makes (Direct3DCreate9, Direct3DCreate9Ex) has its CreateDevice and
 * CreateDeviceEx wrapped, and every device made is handed to ac_frame_d3d9.c to wrap its Present: devices
 * made with other flags have virtual tables of their own, which the portable backend wraps one by one.
 */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <d3d9.h>
#include "ac_hook.h"
#include "ac_frame_hook.h"

#define CREATE_DEVICE_SLOT 16               /* IDirect3D9::CreateDevice */
#define CREATE_DEVICE_EX_SLOT 20            /* IDirect3D9Ex::CreateDeviceEx */
#define CREATE_TEXTURE_SLOT 23              /* IDirect3DDevice9::CreateTexture */
#define CREATE_VOLUME_TEXTURE_SLOT 24       /* IDirect3DDevice9::CreateVolumeTexture */
#define CREATE_CUBE_TEXTURE_SLOT 25         /* IDirect3DDevice9::CreateCubeTexture */
#define CREATE_VERTEX_BUFFER_SLOT 26        /* IDirect3DDevice9::CreateVertexBuffer */
#define CREATE_INDEX_BUFFER_SLOT 27         /* IDirect3DDevice9::CreateIndexBuffer */
#define UPGRADED_OBJECTS 16
#define DESKTOP_NAME_CHARS 256

typedef IDirect3D9 *(WINAPI *CreateFn)(UINT);
typedef HRESULT (WINAPI *CreateExFn)(UINT, IDirect3D9Ex **);
typedef HRESULT (STDMETHODCALLTYPE *CreateDeviceFn)(IDirect3D9 *, UINT, D3DDEVTYPE, HWND, DWORD,
                                                    D3DPRESENT_PARAMETERS *, IDirect3DDevice9 **);
typedef HRESULT (STDMETHODCALLTYPE *CreateDeviceExFn)(IDirect3D9Ex *, UINT, D3DDEVTYPE, HWND, DWORD,
                                                      D3DPRESENT_PARAMETERS *, D3DDISPLAYMODEEX *,
                                                      IDirect3DDevice9Ex **);

/* ac_frame_d3d9.c: wrap a slot per table; wrap a new device's Present. */
void d3d9_hook_twice(void *object, int slot, void *const detours[2], void *targets[2], void **originals[2]);
void d3d9_device_made(IDirect3DDevice9 *device);
typedef HRESULT (STDMETHODCALLTYPE *CreateTextureFn)(IDirect3DDevice9 *, UINT, UINT, UINT, DWORD, D3DFORMAT, D3DPOOL,
                                                     IDirect3DTexture9 **, HANDLE *);
typedef HRESULT (STDMETHODCALLTYPE *CreateVolumeTextureFn)(IDirect3DDevice9 *, UINT, UINT, UINT, UINT, DWORD,
                                                           D3DFORMAT, D3DPOOL, IDirect3DVolumeTexture9 **, HANDLE *);
typedef HRESULT (STDMETHODCALLTYPE *CreateCubeTextureFn)(IDirect3DDevice9 *, UINT, UINT, DWORD, D3DFORMAT, D3DPOOL,
                                                         IDirect3DCubeTexture9 **, HANDLE *);
typedef HRESULT (STDMETHODCALLTYPE *CreateVertexBufferFn)(IDirect3DDevice9 *, UINT, DWORD, DWORD, D3DPOOL,
                                                          IDirect3DVertexBuffer9 **, HANDLE *);
typedef HRESULT (STDMETHODCALLTYPE *CreateIndexBufferFn)(IDirect3DDevice9 *, UINT, DWORD, D3DFORMAT, D3DPOOL,
                                                         IDirect3DIndexBuffer9 **, HANDLE *);

static CreateFn g_create9;
static CreateExFn g_create9ex;
static CreateDeviceFn g_create_device[2];
static void *g_create_device_target[2];
static CreateDeviceExFn g_create_device_ex[2];
static void *g_create_device_ex_target[2];
static CreateTextureFn g_create_texture;
static CreateVolumeTextureFn g_create_volume_texture;
static CreateCubeTextureFn g_create_cube_texture;
static CreateVertexBufferFn g_create_vertex_buffer;
static CreateIndexBufferFn g_create_index_buffer;
static void *g_upgraded[UPGRADED_OBJECTS];  /* the Direct3D 9Ex objects handed out for plain ones */
static LONG g_next_upgraded;

/* Whether the calling thread's desktop is the one on show (the input desktop). */
static BOOL desktop_on_show(void)
{
    wchar_t own[DESKTOP_NAME_CHARS], shown[DESKTOP_NAME_CHARS];
    DWORD needed = 0;
    HDESK input = OpenInputDesktop(0, FALSE, DESKTOP_READOBJECTS);
    BOOL same = FALSE;
    if (input == NULL) {
        return FALSE;                           /* a locked session's secure desktop: not ours */
    }
    if (GetUserObjectInformationW(input, UOI_NAME, shown, sizeof(shown), &needed)
        && GetUserObjectInformationW(GetThreadDesktop(GetCurrentThreadId()), UOI_NAME, own, sizeof(own), &needed)) {
        same = lstrcmpiW(own, shown) == 0;
    }
    CloseDesktop(input);
    return same;
}

static BOOL upgraded_object(void *direct3d)
{
    int index;
    for (index = 0; index < UPGRADED_OBJECTS; index++) {
        if (g_upgraded[index] == direct3d) {
            return TRUE;
        }
    }
    return FALSE;
}

/* Whether a device came from an object handed out in place of a plain one. */
static BOOL upgraded_device(IDirect3DDevice9 *device)
{
    IDirect3D9 *direct3d = NULL;
    BOOL upgraded;
    if (FAILED(IDirect3DDevice9_GetDirect3D(device, &direct3d))) {
        return FALSE;
    }
    upgraded = upgraded_object(direct3d);
    IDirect3D9_Release(direct3d);
    return upgraded;
}

HRESULT d3d9_present_result(IDirect3DDevice9 *device, HRESULT result)
{
    return result == S_PRESENT_OCCLUDED && upgraded_device(device) ? S_OK : result;
}

/* A managed resource is refused by a 9Ex device: the pool it is made in there instead. */
static BOOL managed_on_ex(IDirect3DDevice9 *device, D3DPOOL pool)
{
    IDirect3DDevice9Ex *extended = NULL;
    if (pool != D3DPOOL_MANAGED || FAILED(IDirect3DDevice9_QueryInterface(device, &IID_IDirect3DDevice9Ex,
                                                                          (void **)&extended))) {
        return FALSE;
    }
    IDirect3DDevice9Ex_Release(extended);
    return TRUE;
}

static HRESULT STDMETHODCALLTYPE hooked_create_texture(IDirect3DDevice9 *device, UINT width, UINT height, UINT levels,
                                                       DWORD usage, D3DFORMAT format, D3DPOOL pool,
                                                       IDirect3DTexture9 **texture, HANDLE *shared)
{
    HRESULT result;
    if (!managed_on_ex(device, pool)) {
        return g_create_texture(device, width, height, levels, usage, format, pool, texture, shared);
    }
    result = g_create_texture(device, width, height, levels, usage | D3DUSAGE_DYNAMIC, format, D3DPOOL_DEFAULT,
                              texture, shared);
    return SUCCEEDED(result) ? result
                             : g_create_texture(device, width, height, levels, usage, format, D3DPOOL_DEFAULT,
                                                texture, shared);
}

static HRESULT STDMETHODCALLTYPE hooked_create_volume_texture(IDirect3DDevice9 *device, UINT width, UINT height,
                                                              UINT depth, UINT levels, DWORD usage, D3DFORMAT format,
                                                              D3DPOOL pool, IDirect3DVolumeTexture9 **texture,
                                                              HANDLE *shared)
{
    HRESULT result;
    if (!managed_on_ex(device, pool)) {
        return g_create_volume_texture(device, width, height, depth, levels, usage, format, pool, texture, shared);
    }
    result = g_create_volume_texture(device, width, height, depth, levels, usage | D3DUSAGE_DYNAMIC, format,
                                     D3DPOOL_DEFAULT, texture, shared);
    return SUCCEEDED(result) ? result
                             : g_create_volume_texture(device, width, height, depth, levels, usage, format,
                                                       D3DPOOL_DEFAULT, texture, shared);
}

static HRESULT STDMETHODCALLTYPE hooked_create_cube_texture(IDirect3DDevice9 *device, UINT edge, UINT levels,
                                                            DWORD usage, D3DFORMAT format, D3DPOOL pool,
                                                            IDirect3DCubeTexture9 **texture, HANDLE *shared)
{
    HRESULT result;
    if (!managed_on_ex(device, pool)) {
        return g_create_cube_texture(device, edge, levels, usage, format, pool, texture, shared);
    }
    result = g_create_cube_texture(device, edge, levels, usage | D3DUSAGE_DYNAMIC, format, D3DPOOL_DEFAULT, texture,
                                   shared);
    return SUCCEEDED(result) ? result
                             : g_create_cube_texture(device, edge, levels, usage, format, D3DPOOL_DEFAULT, texture,
                                                     shared);
}

static HRESULT STDMETHODCALLTYPE hooked_create_vertex_buffer(IDirect3DDevice9 *device, UINT length, DWORD usage,
                                                             DWORD fvf, D3DPOOL pool, IDirect3DVertexBuffer9 **buffer,
                                                             HANDLE *shared)
{
    return g_create_vertex_buffer(device, length, usage, fvf, managed_on_ex(device, pool) ? D3DPOOL_DEFAULT : pool,
                                  buffer, shared);
}

static HRESULT STDMETHODCALLTYPE hooked_create_index_buffer(IDirect3DDevice9 *device, UINT length, DWORD usage,
                                                            D3DFORMAT format, D3DPOOL pool,
                                                            IDirect3DIndexBuffer9 **buffer, HANDLE *shared)
{
    return g_create_index_buffer(device, length, usage, format, managed_on_ex(device, pool) ? D3DPOOL_DEFAULT : pool,
                                 buffer, shared);
}

static void hook_slot(void *object, int slot, void *detour, void **original)
{
    ac_hook_slot(object, slot, detour, original);   /* each table, for the portable backend */
}

/* The resource calls of a 9Ex device, wrapped before the program gets its first one. */
static void hook_resources(IDirect3DDevice9 *device)
{
    hook_slot(device, CREATE_TEXTURE_SLOT, (void *)hooked_create_texture, (void **)&g_create_texture);
    hook_slot(device, CREATE_VOLUME_TEXTURE_SLOT, (void *)hooked_create_volume_texture,
              (void **)&g_create_volume_texture);
    hook_slot(device, CREATE_CUBE_TEXTURE_SLOT, (void *)hooked_create_cube_texture, (void **)&g_create_cube_texture);
    hook_slot(device, CREATE_VERTEX_BUFFER_SLOT, (void *)hooked_create_vertex_buffer,
              (void **)&g_create_vertex_buffer);
    hook_slot(device, CREATE_INDEX_BUFFER_SLOT, (void *)hooked_create_index_buffer, (void **)&g_create_index_buffer);
}

static void device_made(IDirect3D9 *direct3d, IDirect3DDevice9 *device)
{
    d3d9_device_made(device);
    if (upgraded_object(direct3d)) {
        hook_resources(device);
    }
}

static HRESULT create_device(int which, IDirect3D9 *direct3d, UINT adapter, D3DDEVTYPE type, HWND focus, DWORD flags,
                             D3DPRESENT_PARAMETERS *parameters, IDirect3DDevice9 **device)
{
    HRESULT result = g_create_device[which](direct3d, adapter, type, focus, flags, parameters, device);
    if (SUCCEEDED(result) && device != NULL && *device != NULL) {
        device_made(direct3d, *device);
    }
    return result;
}

static HRESULT STDMETHODCALLTYPE hooked_create_device_0(IDirect3D9 *direct3d, UINT adapter, D3DDEVTYPE type,
                                                        HWND focus, DWORD flags, D3DPRESENT_PARAMETERS *parameters,
                                                        IDirect3DDevice9 **device)
{
    return create_device(0, direct3d, adapter, type, focus, flags, parameters, device);
}

static HRESULT STDMETHODCALLTYPE hooked_create_device_1(IDirect3D9 *direct3d, UINT adapter, D3DDEVTYPE type,
                                                        HWND focus, DWORD flags, D3DPRESENT_PARAMETERS *parameters,
                                                        IDirect3DDevice9 **device)
{
    return create_device(1, direct3d, adapter, type, focus, flags, parameters, device);
}

static HRESULT create_device_ex(int which, IDirect3D9Ex *direct3d, UINT adapter, D3DDEVTYPE type, HWND focus,
                                DWORD flags, D3DPRESENT_PARAMETERS *parameters, D3DDISPLAYMODEEX *mode,
                                IDirect3DDevice9Ex **device)
{
    HRESULT result = g_create_device_ex[which](direct3d, adapter, type, focus, flags, parameters, mode, device);
    if (SUCCEEDED(result) && device != NULL && *device != NULL) {
        device_made((IDirect3D9 *)direct3d, (IDirect3DDevice9 *)*device);
    }
    return result;
}

static HRESULT STDMETHODCALLTYPE hooked_create_device_ex_0(IDirect3D9Ex *direct3d, UINT adapter, D3DDEVTYPE type,
                                                           HWND focus, DWORD flags, D3DPRESENT_PARAMETERS *parameters,
                                                           D3DDISPLAYMODEEX *mode, IDirect3DDevice9Ex **device)
{
    return create_device_ex(0, direct3d, adapter, type, focus, flags, parameters, mode, device);
}

static HRESULT STDMETHODCALLTYPE hooked_create_device_ex_1(IDirect3D9Ex *direct3d, UINT adapter, D3DDEVTYPE type,
                                                           HWND focus, DWORD flags, D3DPRESENT_PARAMETERS *parameters,
                                                           D3DDISPLAYMODEEX *mode, IDirect3DDevice9Ex **device)
{
    return create_device_ex(1, direct3d, adapter, type, focus, flags, parameters, mode, device);
}

/* Wrap a Direct3D 9 object's device creation (an Ex object's CreateDeviceEx too). */
static void watch_object(IDirect3D9 *direct3d, BOOL extended)
{
    static void *const create[2] = {(void *)hooked_create_device_0, (void *)hooked_create_device_1};
    static void *const create_ex[2] = {(void *)hooked_create_device_ex_0, (void *)hooked_create_device_ex_1};
    void **originals[2] = {(void **)&g_create_device[0], (void **)&g_create_device[1]};
    void **originals_ex[2] = {(void **)&g_create_device_ex[0], (void **)&g_create_device_ex[1]};
    d3d9_hook_twice(direct3d, CREATE_DEVICE_SLOT, create, g_create_device_target, originals);
    if (extended) {
        d3d9_hook_twice(direct3d, CREATE_DEVICE_EX_SLOT, create_ex, g_create_device_ex_target, originals_ex);
    }
}

static IDirect3D9 *WINAPI hooked_create9(UINT version)
{
    IDirect3D9Ex *extended = NULL;
    IDirect3D9 *plain;
    if (desktop_on_show() || g_create9ex == NULL || FAILED(g_create9ex(version, &extended))) {
        plain = g_create9(version);
        if (plain != NULL) {
            watch_object(plain, FALSE);
        }
        return plain;
    }
    g_upgraded[InterlockedIncrement(&g_next_upgraded) % UPGRADED_OBJECTS] = extended;
    watch_object((IDirect3D9 *)extended, TRUE);
    return (IDirect3D9 *)extended;
}

static HRESULT WINAPI hooked_create9ex(UINT version, IDirect3D9Ex **direct3d)
{
    HRESULT result = g_create9ex(version, direct3d);
    if (SUCCEEDED(result) && direct3d != NULL && *direct3d != NULL) {
        watch_object((IDirect3D9 *)*direct3d, TRUE);
    }
    return result;
}

void hook_d3d9_upgrade(HMODULE d3d9)
{
    void *create;
    if (d3d9 == NULL || g_create9 != NULL) {
        return;
    }
    create = (void *)GetProcAddress(d3d9, "Direct3DCreate9");
    if (create != NULL && ac_hook_export(d3d9, "Direct3DCreate9Ex", (void *)hooked_create9ex, (void **)&g_create9ex)) {
        ac_hook_export(d3d9, "Direct3DCreate9", (void *)hooked_create9, (void **)&g_create9);
    }
}
