/* d3d11_clear <title> <seconds> <flip:0|1> <present1:0|1>: a window cleared by Direct3D 11 to (25, g, 153), g changing each frame.
   A test target of test_background_desktop_framehook.py, compiled there with MSVC. */
#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <stdio.h>
#include <stdlib.h>
int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    int argc; wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    double seconds = argc > 2 ? _wtof(argv[2]) : 20; int flip = argc > 3 ? _wtoi(argv[3]) : 1; int p1 = argc > 4 ? _wtoi(argv[4]) : 0;
    WNDCLASSW wc = {0}; HWND hwnd; ID3D11Device *dev; ID3D11DeviceContext *ctx; IDXGISwapChain *sc = NULL; IDXGISwapChain1 *sc1 = NULL;
    ID3D11Texture2D *back; ID3D11RenderTargetView *rtv; DWORD end; int frame = 0; MSG msg;
    (void)prev; (void)cmd; (void)show;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    wc.lpfnWndProc = DefWindowProcW; wc.hInstance = inst; wc.lpszClassName = L"acD3dClear"; RegisterClassW(&wc);
    hwnd = CreateWindowExW(0, wc.lpszClassName, argc > 1 ? argv[1] : L"ac-d3d", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 400, 300, NULL, NULL, inst, NULL);
    D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &dev, NULL, &ctx);
    {
        IDXGIDevice *dd; IDXGIAdapter *ad; IDXGIFactory2 *f;
        ID3D11Device_QueryInterface(dev, &IID_IDXGIDevice, (void **)&dd); IDXGIDevice_GetAdapter(dd, &ad);
        IDXGIAdapter_GetParent(ad, &IID_IDXGIFactory2, (void **)&f);
        DXGI_SWAP_CHAIN_DESC1 d = {0}; d.Format = DXGI_FORMAT_B8G8R8A8_UNORM; d.SampleDesc.Count = 1;
        d.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT; d.BufferCount = 2;
        d.SwapEffect = flip ? DXGI_SWAP_EFFECT_FLIP_DISCARD : DXGI_SWAP_EFFECT_DISCARD; if (!flip) d.BufferCount = 1;
        IDXGIFactory2_CreateSwapChainForHwnd(f, (IUnknown *)dev, hwnd, &d, NULL, NULL, &sc1);
        IDXGISwapChain1_QueryInterface(sc1, &IID_IDXGISwapChain, (void **)&sc);
    }
    end = GetTickCount() + (DWORD)(seconds * 1000);
    while (GetTickCount() < end) {
        float colour[4];
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) { TranslateMessage(&msg); DispatchMessageW(&msg); }
        IDXGISwapChain_GetBuffer(sc, 0, &IID_ID3D11Texture2D, (void **)&back);
        ID3D11Device_CreateRenderTargetView(dev, (ID3D11Resource *)back, NULL, &rtv);
        colour[0] = 25 / 255.f; colour[1] = ((frame * 23) % 256) / 255.f; colour[2] = 153 / 255.f; colour[3] = 1;
        ID3D11DeviceContext_ClearRenderTargetView(ctx, rtv, colour);
        if (p1) { DXGI_PRESENT_PARAMETERS pp = {0}; IDXGISwapChain1_Present1(sc1, 1, 0, &pp); }
        else IDXGISwapChain_Present(sc, 1, 0);
        ID3D11RenderTargetView_Release(rtv); ID3D11Texture2D_Release(back);
        frame++; Sleep(50);
    }
    return 0;
}
