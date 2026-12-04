/* d3d11_clear <title> <seconds> <flip:0|1> <present1:0|1> [<format>]: a window cleared by Direct3D 11 to
   (25, g, 153) in sRGB, g changing each frame. format: 0 B8G8R8A8 (default), 1 R10G10B10A2 SDR,
   2 R10G10B10A2 HDR10 (exits 6 where the swap chain cannot present in it: the display is not in HDR), 3 R16G16B16A16 float
   scRGB. A test target of test_background_desktop_framehook.py, compiled there with MSVC. */
#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_4.h>
#include <stdlib.h>
#include "gpu_colour.h"

#define NO_COLOUR_SPACE 6

static const DXGI_FORMAT FORMATS[4] = {DXGI_FORMAT_B8G8R8A8_UNORM, DXGI_FORMAT_R10G10B10A2_UNORM,
                                       DXGI_FORMAT_R10G10B10A2_UNORM, DXGI_FORMAT_R16G16B16A16_FLOAT};
static const Encoding ENCODINGS[4] = {ENCODE_SDR, ENCODE_SDR, ENCODE_PQ, ENCODE_LINEAR};

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    int argc; wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    double seconds = argc > 2 ? _wtof(argv[2]) : 20; int flip = argc > 3 ? _wtoi(argv[3]) : 1; int p1 = argc > 4 ? _wtoi(argv[4]) : 0;
    int format = argc > 5 ? _wtoi(argv[5]) % 4 : 0;
    WNDCLASSW wc = {0}; HWND hwnd; ID3D11Device *dev; ID3D11DeviceContext *ctx; IDXGISwapChain *sc = NULL; IDXGISwapChain1 *sc1 = NULL;
    ID3D11Texture2D *back; ID3D11RenderTargetView *rtv; DWORD end; int frame = 0; MSG msg;
    (void)prev; (void)cmd; (void)show;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    wc.lpfnWndProc = DefWindowProcW; wc.hInstance = inst; wc.lpszClassName = L"acD3dClear"; RegisterClassW(&wc);
    hwnd = CreateWindowExW(0, wc.lpszClassName, argc > 1 ? argv[1] : L"ac-d3d", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 400, 300, NULL, NULL, inst, NULL);
    if (FAILED(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &dev, NULL, &ctx))) return 2;
    {
        IDXGIDevice *dd; IDXGIAdapter *ad; IDXGIFactory2 *f; IDXGISwapChain3 *sc3;
        ID3D11Device_QueryInterface(dev, &IID_IDXGIDevice, (void **)&dd); IDXGIDevice_GetAdapter(dd, &ad);
        IDXGIAdapter_GetParent(ad, &IID_IDXGIFactory2, (void **)&f);
        DXGI_SWAP_CHAIN_DESC1 d = {0}; d.Format = FORMATS[format]; d.SampleDesc.Count = 1;
        d.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT; d.BufferCount = 2;
        d.SwapEffect = flip || format ? DXGI_SWAP_EFFECT_FLIP_DISCARD : DXGI_SWAP_EFFECT_DISCARD; if (d.SwapEffect == DXGI_SWAP_EFFECT_DISCARD) d.BufferCount = 1;
        if (FAILED(IDXGIFactory2_CreateSwapChainForHwnd(f, (IUnknown *)dev, hwnd, &d, NULL, NULL, &sc1))) return 3;
        IDXGISwapChain1_QueryInterface(sc1, &IID_IDXGISwapChain, (void **)&sc);
        if (format >= 2 && SUCCEEDED(IDXGISwapChain1_QueryInterface(sc1, &IID_IDXGISwapChain3, (void **)&sc3))) {
            DXGI_COLOR_SPACE_TYPE space = format == 2 ? DXGI_COLOR_SPACE_RGB_FULL_G2084_NONE_P2020 : DXGI_COLOR_SPACE_RGB_FULL_G10_NONE_P709;
            UINT support = 0;
            IDXGISwapChain3_CheckColorSpaceSupport(sc3, space, &support);
            if (format == 2 && !(support & DXGI_SWAP_CHAIN_COLOR_SPACE_SUPPORT_FLAG_PRESENT)) return NO_COLOUR_SPACE;
            if (FAILED(IDXGISwapChain3_SetColorSpace1(sc3, space)) && format == 2) return NO_COLOUR_SPACE;
            IDXGISwapChain3_Release(sc3);
        }
    }
    end = GetTickCount() + (DWORD)(seconds * 1000);
    while (GetTickCount() < end) {
        float colour[4];
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) { TranslateMessage(&msg); DispatchMessageW(&msg); }
        IDXGISwapChain_GetBuffer(sc, 0, &IID_ID3D11Texture2D, (void **)&back);
        ID3D11Device_CreateRenderTargetView(dev, (ID3D11Resource *)back, NULL, &rtv);
        target_colour(frame, ENCODINGS[format], colour);
        ID3D11DeviceContext_ClearRenderTargetView(ctx, rtv, colour);
        if (p1) { DXGI_PRESENT_PARAMETERS pp = {0}; IDXGISwapChain1_Present1(sc1, 1, 0, &pp); }
        else IDXGISwapChain_Present(sc, 1, 0);
        ID3D11RenderTargetView_Release(rtv); ID3D11Texture2D_Release(back);
        frame++; Sleep(50);
    }
    return 0;
}
