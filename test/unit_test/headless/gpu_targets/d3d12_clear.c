/* d3d12_clear <title> <seconds>: a window cleared by Direct3D 12 to (25, g, 153), g changing each frame.
   A test target of test_background_desktop_framehook.py, compiled there with MSVC. */
#define COBJMACROS
#include <windows.h>
#include <d3d12.h>
#include <dxgi1_4.h>
#include <stdlib.h>
static void barrier(ID3D12GraphicsCommandList *l, ID3D12Resource *r, D3D12_RESOURCE_STATES a, D3D12_RESOURCE_STATES b)
{
    D3D12_RESOURCE_BARRIER x = {0};
    x.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION; x.Transition.pResource = r;
    x.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES; x.Transition.StateBefore = a; x.Transition.StateAfter = b;
    ID3D12GraphicsCommandList_ResourceBarrier(l, 1, &x);
}
int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    int argc, frame = 0, i; wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    double seconds = argc > 2 ? _wtof(argv[2]) : 20; DWORD end; MSG msg; WNDCLASSW wc = {0}; HWND hwnd;
    ID3D12Device *dev; ID3D12CommandQueue *q; IDXGIFactory4 *f; IDXGISwapChain1 *sc1; IDXGISwapChain3 *sc;
    ID3D12DescriptorHeap *heap; ID3D12Resource *bufs[2]; ID3D12CommandAllocator *al; ID3D12GraphicsCommandList *list;
    ID3D12Fence *fence; HANDLE ev = CreateEventW(NULL, FALSE, FALSE, NULL); UINT64 value = 0; UINT step;
    D3D12_COMMAND_QUEUE_DESC qd = {0}; DXGI_SWAP_CHAIN_DESC1 d = {0}; D3D12_DESCRIPTOR_HEAP_DESC hd = {0};
    D3D12_CPU_DESCRIPTOR_HANDLE base, h;
    (void)prev; (void)cmd; (void)show;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    wc.lpfnWndProc = DefWindowProcW; wc.hInstance = inst; wc.lpszClassName = L"acD3d12Clear"; RegisterClassW(&wc);
    hwnd = CreateWindowExW(0, wc.lpszClassName, argc > 1 ? argv[1] : L"ac-d3d12", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 400, 300, NULL, NULL, inst, NULL);
    if (FAILED(D3D12CreateDevice(NULL, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device, (void **)&dev))) return 2;
    qd.Type = D3D12_COMMAND_LIST_TYPE_DIRECT; ID3D12Device_CreateCommandQueue(dev, &qd, &IID_ID3D12CommandQueue, (void **)&q);
    CreateDXGIFactory2(0, &IID_IDXGIFactory4, (void **)&f);
    d.Format = DXGI_FORMAT_R8G8B8A8_UNORM; d.SampleDesc.Count = 1; d.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT; d.BufferCount = 2; d.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    if (FAILED(IDXGIFactory4_CreateSwapChainForHwnd(f, (IUnknown *)q, hwnd, &d, NULL, NULL, &sc1))) return 3;
    IDXGISwapChain1_QueryInterface(sc1, &IID_IDXGISwapChain3, (void **)&sc);
    hd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_RTV; hd.NumDescriptors = 2; ID3D12Device_CreateDescriptorHeap(dev, &hd, &IID_ID3D12DescriptorHeap, (void **)&heap);
    step = ID3D12Device_GetDescriptorHandleIncrementSize(dev, D3D12_DESCRIPTOR_HEAP_TYPE_RTV);
    ID3D12DescriptorHeap_GetCPUDescriptorHandleForHeapStart(heap, &base);
    for (i = 0; i < 2; i++) { IDXGISwapChain3_GetBuffer(sc, i, &IID_ID3D12Resource, (void **)&bufs[i]); h.ptr = base.ptr + (SIZE_T)i * step; ID3D12Device_CreateRenderTargetView(dev, bufs[i], NULL, h); }
    ID3D12Device_CreateCommandAllocator(dev, D3D12_COMMAND_LIST_TYPE_DIRECT, &IID_ID3D12CommandAllocator, (void **)&al);
    ID3D12Device_CreateCommandList(dev, 0, D3D12_COMMAND_LIST_TYPE_DIRECT, al, NULL, &IID_ID3D12GraphicsCommandList, (void **)&list);
    ID3D12GraphicsCommandList_Close(list);
    ID3D12Device_CreateFence(dev, 0, D3D12_FENCE_FLAG_NONE, &IID_ID3D12Fence, (void **)&fence);
    end = GetTickCount() + (DWORD)(seconds * 1000);
    while (GetTickCount() < end) {
        UINT idx = IDXGISwapChain3_GetCurrentBackBufferIndex(sc); float colour[4]; ID3D12CommandList *lists[1];
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) { TranslateMessage(&msg); DispatchMessageW(&msg); }
        ID3D12CommandAllocator_Reset(al); ID3D12GraphicsCommandList_Reset(list, al, NULL);
        barrier(list, bufs[idx], D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_RENDER_TARGET);
        colour[0] = 25 / 255.f; colour[1] = ((frame * 23) % 256) / 255.f; colour[2] = 153 / 255.f; colour[3] = 1;
        h.ptr = base.ptr + (SIZE_T)idx * step; ID3D12GraphicsCommandList_ClearRenderTargetView(list, h, colour, 0, NULL);
        barrier(list, bufs[idx], D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_PRESENT);
        ID3D12GraphicsCommandList_Close(list); lists[0] = (ID3D12CommandList *)list;
        ID3D12CommandQueue_ExecuteCommandLists(q, 1, lists);
        IDXGISwapChain3_Present(sc, 1, 0);
        ID3D12CommandQueue_Signal(q, fence, ++value); ID3D12Fence_SetEventOnCompletion(fence, value, ev); WaitForSingleObject(ev, INFINITE);
        frame++; Sleep(50);
    }
    return 0;
}
