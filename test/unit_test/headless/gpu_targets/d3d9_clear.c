/* d3d9_clear <title> <seconds> <ex:0|1> [<multisampled:0|1>]: a window cleared by Direct3D 9 (or 9Ex, presenting
   with PresentEx) to (25, g, 153), g changing each frame; multisampled asks for a 4x back buffer.
   A test target of test_background_desktop_framehook.py, compiled there with MSVC. */
#define COBJMACROS
#include <windows.h>
#include <d3d9.h>
#include <stdlib.h>
#include "gpu_colour.h"

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    int argc, frame = 0; wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    double seconds = argc > 2 ? _wtof(argv[2]) : 20; int ex = argc > 3 ? _wtoi(argv[3]) : 0;
    int multisampled = argc > 4 ? _wtoi(argv[4]) : 0;
    WNDCLASSW wc = {0}; HWND hwnd; DWORD end; MSG msg; D3DPRESENT_PARAMETERS pp;
    IDirect3D9 *d3d = NULL; IDirect3D9Ex *d3dex = NULL; IDirect3DDevice9 *dev = NULL; IDirect3DDevice9Ex *devex = NULL;
    (void)prev; (void)cmd; (void)show;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    wc.lpfnWndProc = DefWindowProcW; wc.hInstance = inst; wc.lpszClassName = L"acD3d9Clear"; RegisterClassW(&wc);
    hwnd = CreateWindowExW(0, wc.lpszClassName, argc > 1 ? argv[1] : L"ac-d3d9", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 400, 300, NULL, NULL, inst, NULL);
    ZeroMemory(&pp, sizeof(pp));
    pp.Windowed = TRUE; pp.SwapEffect = D3DSWAPEFFECT_DISCARD; pp.hDeviceWindow = hwnd; pp.BackBufferFormat = D3DFMT_X8R8G8B8;
    pp.BackBufferWidth = 384; pp.BackBufferHeight = 261;   /* a minimized window has no size to take */
    pp.MultiSampleType = multisampled ? D3DMULTISAMPLE_4_SAMPLES : D3DMULTISAMPLE_NONE;
    if (ex) {
        if (FAILED(Direct3DCreate9Ex(D3D_SDK_VERSION, &d3dex))) return 2;
        if (FAILED(IDirect3D9Ex_CreateDeviceEx(d3dex, D3DADAPTER_DEFAULT, D3DDEVTYPE_HAL, hwnd, D3DCREATE_HARDWARE_VERTEXPROCESSING, &pp, NULL, &devex))) return 3;
        dev = (IDirect3DDevice9 *)devex;
    } else {
        d3d = Direct3DCreate9(D3D_SDK_VERSION);
        if (d3d == NULL) return 2;
        if (FAILED(IDirect3D9_CreateDevice(d3d, D3DADAPTER_DEFAULT, D3DDEVTYPE_HAL, hwnd, D3DCREATE_HARDWARE_VERTEXPROCESSING, &pp, &dev))) return 3;
    }
    if (!ex) {   /* a managed texture, made and written as a plain Direct3D 9 program does (exits 7 if it cannot be) */
        IDirect3DTexture9 *managed = NULL; D3DLOCKED_RECT locked;
        if (FAILED(IDirect3DDevice9_CreateTexture(dev, 64, 64, 1, 0, D3DFMT_A8R8G8B8, D3DPOOL_MANAGED, &managed, NULL))
            || FAILED(IDirect3DTexture9_LockRect(managed, 0, &locked, NULL, 0))) return 7;
        ((DWORD *)locked.pBits)[0] = 0xff1999aa;
        IDirect3DTexture9_UnlockRect(managed, 0);
        IDirect3DDevice9_SetTexture(dev, 0, (IDirect3DBaseTexture9 *)managed);
    }
    end = GetTickCount() + (DWORD)(seconds * 1000);
    while (GetTickCount() < end) {
        float c[4];
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) { TranslateMessage(&msg); DispatchMessageW(&msg); }
        target_colour(frame, ENCODE_SDR, c);
        IDirect3DDevice9_Clear(dev, 0, NULL, D3DCLEAR_TARGET, D3DCOLOR_COLORVALUE(c[0], c[1], c[2], 1.0f), 1.0f, 0);
        if (ex) IDirect3DDevice9Ex_PresentEx(devex, NULL, NULL, NULL, NULL, 0);
        else IDirect3DDevice9_Present(dev, NULL, NULL, NULL, NULL);
        frame++; Sleep(50);
    }
    return 0;
}
