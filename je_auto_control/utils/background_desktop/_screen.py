"""Whether the user's screen is being composed: the display's power state, a locked session, waking it.

Windows composes nothing while the display is off, so a GPU-drawn window in the off-screen mode then has
no picture. While the session is locked it keeps a window's last picture, but frames drawn after the
lock never reach it (measured: an animated OpenGL window stayed black, typing and UI Automation still
worked). These tell an agent why a capture came back blank, and can turn the display back on when asked.
"""
import ctypes
import struct
import sys
import time
from ctypes import wintypes
from typing import Any, Optional

if sys.platform != "win32":
    raise ImportError("background desktops need Windows")

#: ``GUID_CONSOLE_DISPLAY_STATE``: the console display is off (0), on (1) or dimmed (2).
_DISPLAY_STATE_GUID = "{6FE69556-704A-47A0-8F24-C28D936FDA47}"
DISPLAY_STATES = {0: "off", 1: "on", 2: "dimmed"}
_WM_POWERBROADCAST, _PBT_POWERSETTINGCHANGE = 0x0218, 0x8013
_SETTING_DATA_OFFSET = 20                            # POWERBROADCAST_SETTING: GUID (16), DataLength (4), Data
_WS_POPUP = 0x80000000
_DESKTOP_READOBJECTS = 0x0001
_UOI_NAME = 2
_INPUT_MOUSE, _MOUSEEVENTF_MOVE = 0, 0x0001
_WTS_SESSION_INFO_EX = 25
_WTS_FLAGS_OFFSET = 16
_WTS_SESSIONSTATE_LOCK, _WTS_SESSIONSTATE_UNLOCK = 0, 1
#: How long waking waits for the display to report it is on.
WAKE_WAIT_S = 3.0

_WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class _WindowClass(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", _WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    class _Union(ctypes.Union):
        _fields_ = [("mi", _MouseInput), ("padding", ctypes.c_byte * 32)]

    _anonymous_ = ("union",)
    _fields_ = [("type", wintypes.DWORD), ("union", _Union)]


def _user32() -> Any:
    user32 = ctypes.WinDLL("user32", use_last_error=True)      # private: these signatures stay here
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.RegisterClassW.argtypes = [ctypes.POINTER(_WindowClass)]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.RegisterPowerSettingNotification.restype = wintypes.HANDLE
    user32.RegisterPowerSettingNotification.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    user32.UnregisterPowerSettingNotification.argtypes = [wintypes.HANDLE]
    user32.OpenInputDesktop.restype = wintypes.HANDLE
    user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                 ctypes.POINTER(wintypes.DWORD)]
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int]
    return user32


class DisplayWatcher:
    """The console display's power state, kept current by Windows' notifications.

    Made on a thread that runs a message loop (the window parker's): it owns a window that is never
    shown, the only kind of recipient these notifications have. ``state`` is ``unknown`` until the
    first one, which Windows sends as soon as the window registers.
    """

    def __init__(self) -> None:
        self.state = "unknown"
        self._user32 = _user32()
        self._procedure = _WNDPROC(self._on_message)
        window_class = _WindowClass(lpfnWndProc=self._procedure, lpszClassName=f"AutoControlDisplay{id(self)}")
        self._class = window_class
        self._user32.RegisterClassW(ctypes.byref(window_class))
        self._window = self._user32.CreateWindowExW(0, window_class.lpszClassName, "", _WS_POPUP, 0, 0, 0, 0,
                                                    None, None, None, None)
        guid = (ctypes.c_byte * 16)()
        ctypes.WinDLL("ole32").CLSIDFromString(_DISPLAY_STATE_GUID, ctypes.byref(guid))
        self._registration = self._user32.RegisterPowerSettingNotification(self._window, ctypes.byref(guid), 0)

    def _on_message(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        if message == _WM_POWERBROADCAST and wparam == _PBT_POWERSETTINGCHANGE and lparam:
            value = ctypes.c_uint32.from_address(lparam + _SETTING_DATA_OFFSET).value
            self.state = DISPLAY_STATES.get(value, "unknown")
            return 1
        return int(self._user32.DefWindowProcW(hwnd, message, wparam, lparam))

    def close(self) -> None:
        """Stop listening and destroy the window (on the thread that made it)."""
        if self._registration:
            self._user32.UnregisterPowerSettingNotification(self._registration)
            self._registration = None
        if self._window:
            self._user32.DestroyWindow(self._window)
            self._window = None


def lock_flag_locked(info: bytes) -> Optional[bool]:
    """Read ``WTSINFOEXW``'s ``SessionFlags``: ``True`` locked, ``False`` unlocked, ``None`` if it says neither.

    The level-1 record follows ``Level`` at an 8-byte boundary (it holds 64-bit times), so the flags are the
    fifth 32-bit word.
    """
    if len(info) < _WTS_FLAGS_OFFSET + 4:
        return None
    flags = struct.unpack_from("<i", info, _WTS_FLAGS_OFFSET)[0]
    return {_WTS_SESSIONSTATE_LOCK: True, _WTS_SESSIONSTATE_UNLOCK: False}.get(flags)


def session_locked() -> bool:
    """Whether the user's session is locked, as the session itself reports it.

    Not whether the desktop taking input is another: since Windows 10 the lock screen is a window of the
    user's own desktop, which therefore stays the input desktop while locked. A secure desktop (a UAC
    prompt, Ctrl+Alt+Del) is counted as locked too.
    """
    wtsapi32, kernel32 = ctypes.WinDLL("wtsapi32"), ctypes.WinDLL("kernel32")
    wtsapi32.WTSQuerySessionInformationW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                                                     ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
    wtsapi32.WTSFreeMemory.argtypes = [ctypes.c_void_p]
    buffer, size = ctypes.c_void_p(), wintypes.DWORD()
    if wtsapi32.WTSQuerySessionInformationW(None, kernel32.WTSGetActiveConsoleSessionId(), _WTS_SESSION_INFO_EX,
                                            ctypes.byref(buffer), ctypes.byref(size)):
        try:
            locked = lock_flag_locked(ctypes.string_at(buffer, size.value))
        finally:
            wtsapi32.WTSFreeMemory(buffer)
        if locked:
            return True
    return _secure_desktop_up()


def _secure_desktop_up() -> bool:
    """Whether the desktop taking input is not the user's (a secure desktop is up)."""
    user32 = _user32()
    desktop = user32.OpenInputDesktop(0, False, _DESKTOP_READOBJECTS)
    if not desktop:
        return True                                   # the Winlogon desktop refuses an ordinary process
    try:
        name = ctypes.create_unicode_buffer(64)
        needed = wintypes.DWORD()
        user32.GetUserObjectInformationW(desktop, _UOI_NAME, name, ctypes.sizeof(name), ctypes.byref(needed))
        return name.value.lower() != "default"
    finally:
        user32.CloseDesktop(desktop)


def wake_display(watcher: Optional[DisplayWatcher]) -> bool:
    """Turn the display back on with a mouse event that moves nothing; whether it reports on in time.

    An input event is what wakes a display: the execution-state request that keeps it on cannot. The
    cursor does not move, but the user's idle time starts again, and the desktop is on show.
    """
    event = _Input(type=_INPUT_MOUSE)
    event.mi = _MouseInput(0, 0, 0, _MOUSEEVENTF_MOVE, 0, 0)
    _user32().SendInput(1, ctypes.byref(event), ctypes.sizeof(event))
    deadline = time.monotonic() + WAKE_WAIT_S
    while watcher is not None and watcher.state != "on" and time.monotonic() < deadline:
        time.sleep(0.05)
    return watcher is None or watcher.state == "on"
