"""Win32 calls a background desktop needs, on private ``WinDLL`` handles with their signatures declared.

Imported only on Windows (``ctypes.WINFUNCTYPE`` exists nowhere else). The
handles are private so the ``argtypes`` set here never leak to other users of
``ctypes.windll``.
"""
import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass
from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Iterator

if sys.platform != "win32":
    raise ImportError("background desktops need Windows")

GENERIC_ALL = 0x10000000
CREATE_SUSPENDED = 0x00000004
CREATE_UNICODE_ENVIRONMENT = 0x00000400
CREATE_NO_WINDOW = 0x08000000
PW_RENDERFULLCONTENT = 0x00000002
CWP_SKIPINVISIBLE = 0x0001
CWP_SKIPTRANSPARENT = 0x0004
STILL_ACTIVE = 259
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
DIB_RGB_COLORS = 0
BI_RGB = 0

WM_MOUSEMOVE = 0x0200
WM_SETFOCUS = 0x0007
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_NULL = 0x0000
SMTO_ABORTIFHUNG = 0x0002
VK_MENU = 0x12
MAPVK_VK_TO_VSC = 0

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                  wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

STARTF_USESHOWWINDOW = 0x00000001
STARTF_USEPOSITION = 0x00000004
SW_SHOWNOACTIVATE = 4
SW_SHOWMINNOACTIVE = 7
EVENT_SYSTEM_FOREGROUND = 0x0003
EVENT_OBJECT_CREATE = 0x8000
EVENT_OBJECT_SHOW = 0x8002
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
WM_TIMER = 0x0113
OBJID_WINDOW = 0
WM_QUIT = 0x0012
GWL_STYLE = -16
WS_CHILD = 0x40000000
SWP_ASYNCWINDOWPOS = 0x4000
SWP_PARK = 0x0001 | 0x0004 | 0x0010 | 0x0200 | SWP_ASYNCWINDOWPOS   # NOSIZE|NOZORDER|NOACTIVATE|NOOWNERZORDER
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class StartupInfo(ctypes.Structure):
    """``STARTUPINFOW``: ``lpDesktop`` names the desktop the new process starts on."""

    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class ProcessInformation(ctypes.Structure):
    """``PROCESS_INFORMATION``."""

    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


class GuiThreadInfo(ctypes.Structure):
    """``GUITHREADINFO``: which window of a thread holds the keyboard focus."""

    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _BasicLimits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD)]


class ExtendedLimits(ctypes.Structure):
    """``JOBOBJECT_EXTENDED_LIMIT_INFORMATION``: the job kills what it holds when its last handle closes."""

    _fields_ = [("BasicLimitInformation", _BasicLimits), ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class WindowPlacement(ctypes.Structure):
    """``WINDOWPLACEMENT``: where a window goes when restored, and how it is shown."""

    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                ("rcNormalPosition", wintypes.RECT)]


class BitmapInfoHeader(ctypes.Structure):
    """``BITMAPINFOHEADER`` for a 32-bit top-down DIB."""

    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


@dataclass(frozen=True)
class Win32:
    """The three libraries, signatures declared."""

    user32: Any
    gdi32: Any
    kernel32: Any


def _declare(function: Any, restype: Any, *argtypes: Any) -> None:
    function.restype = restype
    function.argtypes = list(argtypes)


def _declare_user32(user32: Any) -> None:
    hwnd, uint, bool_ = wintypes.HWND, wintypes.UINT, wintypes.BOOL
    _declare(user32.CreateDesktopW, wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p,
             wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p)
    _declare(user32.CloseDesktop, bool_, wintypes.HANDLE)
    _declare(user32.SetThreadDesktop, bool_, wintypes.HANDLE)
    _declare(user32.EnumDesktopWindows, bool_, wintypes.HANDLE, WNDENUMPROC, wintypes.LPARAM)
    _declare(user32.IsWindowVisible, bool_, hwnd)
    _declare(user32.IsWindow, bool_, hwnd)
    _declare(user32.IsChild, bool_, hwnd, hwnd)
    _declare(user32.GetWindowTextW, ctypes.c_int, hwnd, wintypes.LPWSTR, ctypes.c_int)
    _declare(user32.GetClassNameW, ctypes.c_int, hwnd, wintypes.LPWSTR, ctypes.c_int)
    _declare(user32.GetWindowThreadProcessId, wintypes.DWORD, hwnd, ctypes.POINTER(wintypes.DWORD))
    _declare(user32.GetWindowRect, bool_, hwnd, ctypes.POINTER(wintypes.RECT))
    _declare(user32.GetClientRect, bool_, hwnd, ctypes.POINTER(wintypes.RECT))
    _declare(user32.ClientToScreen, bool_, hwnd, ctypes.POINTER(wintypes.POINT))
    _declare(user32.ScreenToClient, bool_, hwnd, ctypes.POINTER(wintypes.POINT))
    _declare(user32.ChildWindowFromPointEx, hwnd, hwnd, wintypes.POINT, uint)
    _declare(user32.PostMessageW, bool_, hwnd, uint, wintypes.WPARAM, wintypes.LPARAM)
    _declare(user32.GetGUIThreadInfo, bool_, wintypes.DWORD, ctypes.POINTER(GuiThreadInfo))
    _declare(user32.MapVirtualKeyW, uint, uint, uint)
    _declare(user32.GetKeyboardState, bool_, ctypes.c_void_p)
    _declare(user32.SetKeyboardState, bool_, ctypes.c_void_p)
    _declare(user32.SendMessageTimeoutW, wintypes.LPARAM, hwnd, uint, wintypes.WPARAM, wintypes.LPARAM, uint, uint,
             ctypes.POINTER(wintypes.DWORD))
    _declare(user32.GetWindowDC, wintypes.HDC, hwnd)
    _declare(user32.ReleaseDC, ctypes.c_int, hwnd, wintypes.HDC)
    _declare(user32.PrintWindow, bool_, hwnd, wintypes.HDC, uint)
    _declare(user32.EnumWindows, bool_, WNDENUMPROC, wintypes.LPARAM)
    _declare(user32.EnumChildWindows, bool_, hwnd, WNDENUMPROC, wintypes.LPARAM)
    _declare(user32.SetWinEventHook, wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE,
             WINEVENTPROC, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD)
    _declare(user32.UnhookWinEvent, bool_, wintypes.HANDLE)
    _declare(user32.SetTimer, ctypes.c_size_t, hwnd, ctypes.c_size_t, uint, ctypes.c_void_p)
    _declare(user32.KillTimer, bool_, hwnd, ctypes.c_size_t)
    _declare(user32.GetMessageW, ctypes.c_int, ctypes.POINTER(wintypes.MSG), hwnd, uint, uint)
    _declare(user32.DispatchMessageW, wintypes.LPARAM, ctypes.POINTER(wintypes.MSG))
    _declare(user32.PostThreadMessageW, bool_, wintypes.DWORD, uint, wintypes.WPARAM, wintypes.LPARAM)
    _declare(user32.SetWindowPos, bool_, hwnd, hwnd, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, uint)
    _declare(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
    _declare(user32.IsIconic, bool_, hwnd)
    _declare(user32.IsZoomed, bool_, hwnd)
    _declare(user32.SetWindowRgn, ctypes.c_int, hwnd, wintypes.HRGN, bool_)
    _declare(user32.GetWindowRgn, ctypes.c_int, hwnd, wintypes.HRGN)
    _declare(user32.GetWindowPlacement, bool_, hwnd, ctypes.POINTER(WindowPlacement))
    _declare(user32.SetWindowPlacement, bool_, hwnd, ctypes.POINTER(WindowPlacement))
    _declare(user32.SetThreadDpiAwarenessContext, ctypes.c_void_p, ctypes.c_void_p)
    _declare(user32.GetWindowDpiAwarenessContext, ctypes.c_void_p, hwnd)
    _declare(user32.GetWindowLongPtrW, ctypes.c_ssize_t, hwnd, ctypes.c_int)
    _declare(user32.GetForegroundWindow, hwnd)
    _declare(user32.SetForegroundWindow, bool_, hwnd)
    _declare(user32.BringWindowToTop, bool_, hwnd)
    _declare(user32.AttachThreadInput, bool_, wintypes.DWORD, wintypes.DWORD, bool_)


def _declare_gdi32(gdi32: Any) -> None:
    hdc = wintypes.HDC
    _declare(gdi32.CreateCompatibleDC, hdc, hdc)
    _declare(gdi32.CreateCompatibleBitmap, wintypes.HBITMAP, hdc, ctypes.c_int, ctypes.c_int)
    _declare(gdi32.SelectObject, wintypes.HGDIOBJ, hdc, wintypes.HGDIOBJ)
    _declare(gdi32.DeleteObject, wintypes.BOOL, wintypes.HGDIOBJ)
    _declare(gdi32.DeleteDC, wintypes.BOOL, hdc)
    _declare(gdi32.CreateRectRgn, wintypes.HRGN, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)
    _declare(gdi32.GetDIBits, ctypes.c_int, hdc, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
             ctypes.c_void_p, wintypes.UINT)


def _declare_kernel32(kernel32: Any) -> None:
    handle, bool_ = wintypes.HANDLE, wintypes.BOOL
    _declare(kernel32.CreateProcessW, bool_, wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
             bool_, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(StartupInfo),
             ctypes.POINTER(ProcessInformation))
    _declare(kernel32.CreateJobObjectW, handle, ctypes.c_void_p, wintypes.LPCWSTR)
    _declare(kernel32.OpenJobObjectW, handle, wintypes.DWORD, bool_, wintypes.LPCWSTR)
    _declare(kernel32.SetInformationJobObject, bool_, handle, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    _declare(kernel32.AssignProcessToJobObject, bool_, handle, handle)
    _declare(kernel32.TerminateJobObject, bool_, handle, wintypes.UINT)
    _declare(kernel32.ResumeThread, wintypes.DWORD, handle)
    _declare(kernel32.TerminateProcess, bool_, handle, wintypes.UINT)
    _declare(kernel32.GetExitCodeProcess, bool_, handle, ctypes.POINTER(wintypes.DWORD))
    _declare(kernel32.CloseHandle, bool_, handle)
    _declare(kernel32.OpenProcess, handle, wintypes.DWORD, bool_, wintypes.DWORD)
    _declare(kernel32.IsProcessInJob, bool_, handle, handle, ctypes.POINTER(bool_))
    _declare(kernel32.QueryInformationJobObject, bool_, handle, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
             ctypes.c_void_p)
    _declare(kernel32.QueryFullProcessImageNameW, bool_, handle, wintypes.DWORD, wintypes.LPWSTR,
             ctypes.POINTER(wintypes.DWORD))
    _declare(kernel32.CreateToolhelp32Snapshot, handle, wintypes.DWORD, wintypes.DWORD)
    _declare(kernel32.Process32FirstW, bool_, handle, ctypes.c_void_p)
    _declare(kernel32.Process32NextW, bool_, handle, ctypes.c_void_p)
    _declare(kernel32.GetCurrentThreadId, wintypes.DWORD)
    _declare(kernel32.SetThreadExecutionState, wintypes.DWORD, wintypes.DWORD)


@lru_cache(maxsize=1)
def api() -> Win32:
    """The libraries with every signature this package calls declared, made once."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _declare_user32(user32)
    _declare_gdi32(gdi32)
    _declare_kernel32(kernel32)
    return Win32(user32=user32, gdi32=gdi32, kernel32=kernel32)


def last_error() -> int:
    """The calling thread's last Win32 error, as ``use_last_error`` kept it."""
    return ctypes.get_last_error()


def window_text(hwnd: int, class_name: bool = False) -> str:
    """A window's title, or its class name."""
    buffer = ctypes.create_unicode_buffer(512)
    user32 = api().user32
    (user32.GetClassNameW if class_name else user32.GetWindowTextW)(hwnd, buffer, len(buffer))
    return buffer.value


@contextmanager
def window_dpi(hwnd: int) -> Iterator[None]:
    """Run the body with this thread as DPI aware as the window is.

    A program that is not per-monitor DPI aware is scaled by Windows: its own coordinates and its own
    painting are logical, smaller than the pixels it covers. Inside the body its rectangle and the bitmap
    ``PrintWindow`` fills are in those logical units.
    """
    user32 = api().user32
    previous = user32.SetThreadDpiAwarenessContext(user32.GetWindowDpiAwarenessContext(hwnd))
    try:
        yield
    finally:
        if previous:
            user32.SetThreadDpiAwarenessContext(previous)


def logical_scale(hwnd: int) -> float:
    """The window's logical units per physical pixel: 1.0 unless Windows scales the program (0.8 for a
    DPI-unaware program at 125 %)."""
    user32 = api().user32
    physical, logical = wintypes.RECT(), wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(physical))
    with window_dpi(hwnd):
        user32.GetWindowRect(hwnd, ctypes.byref(logical))
    width = physical.right - physical.left
    return (logical.right - logical.left) / width if width > 0 else 1.0
