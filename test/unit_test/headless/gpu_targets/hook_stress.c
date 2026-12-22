/* hook_stress <seconds>: the portable hook backend against a program that keeps loading and freeing modules.
   One thread does what the frame hook's own thread does when an export is wrapped (every module's imports are
   looked at), as fast as it can; the main thread loads and frees the DLLs a Direct3D program does. Exits 0 when
   both survive and the wrapper was called; otherwise says where it crashed and exits 1. Compiled by
   test_frame_hook_portable_stress.py with the backend's own source. */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include "ac_hook_portable.c"

static const wchar_t *const MODULES[] = {L"d3d9.dll", L"dxgi.dll", L"d3d11.dll", L"d3d12.dll", L"opengl32.dll",
                                         L"dwmapi.dll", L"uxtheme.dll", L"winmm.dll", L"dbghelp.dll", L"comdlg32.dll"};
static DWORD g_program;
static volatile LONG g_passes, g_loads, g_calls;
static int(WINAPI *g_metrics)(int);

static int WINAPI wrapped_metrics(int index)
{
    InterlockedIncrement(&g_calls);
    return g_metrics(index);
}

static LONG WINAPI report(EXCEPTION_POINTERS *crash)
{
    const EXCEPTION_RECORD *record = crash->ExceptionRecord;
    printf("crashed with %#lx (%s) in the %s thread after %ld passes and %ld loads\n", record->ExceptionCode,
           record->NumberParameters != 0 && record->ExceptionInformation[0] == 1 ? "write" : "read or execute",
           GetCurrentThreadId() == g_program ? "program's" : "hook's", g_passes, g_loads);
    fflush(stdout);
    TerminateProcess(GetCurrentProcess(), 1);
    return EXCEPTION_EXECUTE_HANDLER;
}

static DWORD WINAPI look_at_every_module(LPVOID unused)
{
    (void)unused;
    for (;;) {
        ac_hooks_module_loaded(NULL);
        InterlockedIncrement(&g_passes);
    }
}

int main(int argc, char **argv)
{
    ULONGLONG end = GetTickCount64() + 1000ULL * (argc > 1 ? atoi(argv[1]) : 3);
    size_t index;
    int(WINAPI *looked_up)(int);
    g_program = GetCurrentThreadId();
    SetUnhandledExceptionFilter(report);
    if (!ac_hooks_start() || !ac_hook_export(LoadLibraryW(L"user32.dll"), "GetSystemMetrics", (void *)wrapped_metrics,
                                             (void **)&g_metrics)) {
        printf("the export was not wrapped\n");
        return 2;
    }
    CreateThread(NULL, 0, look_at_every_module, NULL, 0, NULL);
    while (GetTickCount64() < end) {
        for (index = 0; index < sizeof(MODULES) / sizeof(MODULES[0]); index++) {
            HMODULE module = LoadLibraryW(MODULES[index]);
            if (module != NULL) {
                FreeLibrary(module);
                g_loads++;
            }
        }
    }
    looked_up = (int(WINAPI *)(int))(void *)hooked_get_proc(GetModuleHandleW(L"user32.dll"), "GetSystemMetrics");
    looked_up(0);
    printf("survived %ld passes and %ld loads\n", g_passes, g_loads);
    fflush(stdout);
    TerminateProcess(GetCurrentProcess(), g_calls > 0 && g_passes > 0 && g_loads > 0 ? 0 : 3);
    return 0;
}
