/* gl_clear <title> <seconds> [<renderer file>]: a window cleared by OpenGL to (25, g, 153), g changing each
   frame; the renderer's name is written to the file when one is given. Built 32-bit too, for the 32-bit frame hook. A test target of test_background_desktop_framehook.py, compiled there with MSVC. */
#include <windows.h>
#include <GL/gl.h>
#include <stdio.h>
#include <stdlib.h>
#include "gpu_colour.h"

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    int argc, frame = 0; wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    double seconds = argc > 2 ? _wtof(argv[2]) : 20;
    WNDCLASSW wc = {0}; HWND hwnd; HDC dc; DWORD end; MSG msg; PIXELFORMATDESCRIPTOR pfd = {0};
    (void)prev; (void)cmd; (void)show;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    wc.style = CS_OWNDC; wc.lpfnWndProc = DefWindowProcW; wc.hInstance = inst; wc.lpszClassName = L"acGlClear"; RegisterClassW(&wc);
    hwnd = CreateWindowExW(0, wc.lpszClassName, argc > 1 ? argv[1] : L"ac-gl", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 400, 300, NULL, NULL, inst, NULL);
    dc = GetDC(hwnd);
    pfd.nSize = sizeof(pfd); pfd.nVersion = 1; pfd.dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER; pfd.cColorBits = 32;
    SetPixelFormat(dc, ChoosePixelFormat(dc, &pfd), &pfd);
    if (!wglMakeCurrent(dc, wglCreateContext(dc))) return 2;
    if (argc > 3) {
        FILE *renderer = _wfopen(argv[3], L"w");
        if (renderer != NULL) { fputs((const char *)glGetString(GL_RENDERER), renderer); fclose(renderer); }
    }
    end = GetTickCount() + (DWORD)(seconds * 1000);
    while (GetTickCount() < end) {
        float c[4];
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) { TranslateMessage(&msg); DispatchMessageW(&msg); }
        target_colour(frame, ENCODE_SDR, c);
        glClearColor(c[0], c[1], c[2], 1.0f); glClear(GL_COLOR_BUFFER_BIT);
        SwapBuffers(dc);
        frame++; Sleep(50);
    }
    return 0;
}
