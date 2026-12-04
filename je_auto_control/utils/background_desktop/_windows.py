"""Windows on a background desktop: list them, and post mouse and keyboard input to them.

Every function here runs on the desktop's own thread (see ``_worker``).
Input goes as posted window messages, never ``SendInput``: ``SendInput`` only
reaches the desktop the user is looking at, which is the point of not using it.
A posted message changes neither the user's cursor nor their keyboard focus.
"""
import ctypes
import sys
from ctypes import wintypes
from typing import Any, Dict, List, Tuple

from je_auto_control.utils.background_desktop import _win32
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

if sys.platform != "win32":
    raise ImportError("background desktops need Windows")

#: Mouse buttons: (down, up, double-click) messages and the ``MK_*`` flag held while down.
MOUSE_BUTTONS: Dict[str, Tuple[int, int, int, int]] = {
    "left": (0x0201, 0x0202, 0x0203, 0x0001),
    "right": (0x0204, 0x0205, 0x0206, 0x0002),
    "middle": (0x0207, 0x0208, 0x0209, 0x0010),
}
#: Keys whose scan code is an extended one (bit 24 of a key message's ``lParam``).
_EXTENDED_KEYS = frozenset({0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D,
                            0x6F, 0x90, 0xA3, 0xA5})
_KEY_UP_FLAGS = (1 << 30) | (1 << 31)
_EXTENDED_FLAG = 1 << 24
_MAX_CHILD_DEPTH = 32
#: The child window each top-level window was last clicked in: where typing goes when Windows reports no
#: keyboard focus inside it, as for a window never activated (off-screen mode). Only the desktop's thread
#: reads or writes it.
_clicked_in: Dict[int, int] = {}
_CLICKED_LIMIT = 256


def _rect_of(hwnd: int) -> wintypes.RECT:
    rect = wintypes.RECT()
    if not _win32.api().user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise BackgroundDesktopError(f"window {hwnd} is gone")
    return rect


def _process_of(hwnd: int) -> Tuple[int, int]:
    """(thread id, process id) of the thread that made a window."""
    pid = wintypes.DWORD()
    thread_id = _win32.api().user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(thread_id), int(pid.value)


def desktop_windows(desktop: Any) -> List[int]:
    """Every top-level window on a desktop, front to back."""
    found: List[int] = []

    def collect(hwnd: int, _param: int) -> bool:
        found.append(hwnd)
        return True

    _win32.api().user32.EnumDesktopWindows(desktop, _win32.WNDENUMPROC(collect), 0)
    return found


def describe_windows(handles: List[int]) -> List[Dict[str, Any]]:
    """The visible ones among ``handles``, with title, class, process and rectangle."""
    user32 = _win32.api().user32
    windows = []
    for hwnd in handles:
        if not user32.IsWindowVisible(hwnd):
            continue
        rect = _rect_of(hwnd)
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width <= 0 or height <= 0:
            continue
        windows.append({"window": int(hwnd), "title": _win32.window_text(hwnd),
                        "class_name": _win32.window_text(hwnd, class_name=True), "pid": _process_of(hwnd)[1],
                        "rect": [rect.left, rect.top, width, height]})
    return windows

def _by_handle(windows: List[Dict[str, Any]], wanted: int) -> int:
    if any(entry["window"] == wanted for entry in windows):
        return wanted
    raise BackgroundDesktopError(f"window {wanted} is not a visible window of this background desktop")


def _by_title(windows: List[Dict[str, Any]], text: str) -> int:
    needle = text.casefold()
    for entry in windows:
        if needle in entry["title"].casefold():
            return int(entry["window"])
    raise BackgroundDesktopError(f"no window of this background desktop has a title containing {text!r}")


def choose_window(windows: List[Dict[str, Any]], window: Any) -> int:
    """The window a caller means: ``None`` the frontmost titled one, a handle that very window, text a title.

    Only a window that is on this desktop is ever chosen, so no input can be
    sent to a window of the user's own desktop through a handle passed in.
    """
    if not windows:
        raise BackgroundDesktopError("the background desktop shows no window yet")
    if window is None or window == "":
        titled = [entry for entry in windows if entry["title"]]
        return int((titled or windows)[0]["window"])
    if isinstance(window, int) or (isinstance(window, str) and window.isdigit()):
        return _by_handle(windows, int(window))
    return _by_title(windows, str(window))

def _client_point(hwnd: int, screen_x: int, screen_y: int) -> wintypes.POINT:
    point = wintypes.POINT(screen_x, screen_y)
    _win32.api().user32.ScreenToClient(hwnd, ctypes.byref(point))
    return point


def _deepest_child(top: int, screen_x: int, screen_y: int) -> int:
    """The innermost visible child window under a screen point, or ``top`` itself."""
    user32 = _win32.api().user32
    flags = _win32.CWP_SKIPINVISIBLE | _win32.CWP_SKIPTRANSPARENT
    current = top
    for _ in range(_MAX_CHILD_DEPTH):
        child = user32.ChildWindowFromPointEx(current, _client_point(current, screen_x, screen_y), flags)
        if not child or child == current:
            break
        current = child
    return int(current)


def _make_lparam(x: int, y: int) -> int:
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def click(top: int, x: int, y: int, button: str = "left", double: bool = False) -> Dict[str, Any]:
    """Click at (``x``, ``y``) of a window's own picture (its top-left corner is 0, 0), by posted messages."""
    if button not in MOUSE_BUTTONS:
        raise BackgroundDesktopError(f"unknown mouse button {button!r}; use one of {sorted(MOUSE_BUTTONS)}")
    rect = _rect_of(top)
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if not (0 <= x < width and 0 <= y < height):
        raise BackgroundDesktopError(f"({x}, {y}) is outside the window's {width}x{height} picture")
    screen_x, screen_y = rect.left + x, rect.top + y
    target = _deepest_child(top, screen_x, screen_y)
    point = _client_point(target, screen_x, screen_y)
    lparam = _make_lparam(point.x, point.y)
    down, up, double_click, held = MOUSE_BUTTONS[button]
    post = _win32.api().user32.PostMessageW
    if len(_clicked_in) >= _CLICKED_LIMIT:
        _clicked_in.clear()
    _clicked_in[top] = target
    post(target, _win32.WM_MOUSEMOVE, 0, lparam)
    post(target, down, held, lparam)
    post(target, up, 0, lparam)
    if double:
        post(target, double_click, held, lparam)
        post(target, up, 0, lparam)
    return {"window": top, "target": target, "client": [point.x, point.y], "button": button, "double": double}


def _inside(top: int, hwnd: int) -> bool:
    user32 = _win32.api().user32
    return hwnd == top or bool(user32.IsWindow(hwnd) and user32.IsChild(top, hwnd))


def focused_window(top: int) -> int:
    """Where keys for ``top`` go: the window inside it that holds its thread's keyboard focus, else the one
    last clicked in it, else ``top`` itself.

    In the second and third case the window has never had the focus (an off-screen window is never
    activated), and a toolkit that drops keys while it believes it is unfocused (Tk) would ignore what
    follows: it is told it has the focus first, by a posted ``WM_SETFOCUS``. Nothing really moves.
    """
    user32 = _win32.api().user32
    info = _win32.GuiThreadInfo()
    info.cbSize = ctypes.sizeof(info)
    thread_id, _pid = _process_of(top)
    if user32.GetGUIThreadInfo(thread_id, ctypes.byref(info)) and info.hwndFocus and _inside(top, info.hwndFocus):
        return int(info.hwndFocus)
    clicked = _clicked_in.get(top)
    target = clicked if clicked is not None and _inside(top, clicked) else top
    user32.PostMessageW(target, _win32.WM_SETFOCUS, 0, 0)
    return target


def type_text(top: int, text: str) -> Dict[str, Any]:
    """Type ``text`` into the focused control of a window as posted ``WM_CHAR`` messages (UTF-16 units)."""
    target = focused_window(top)
    encoded = text.replace("\r\n", "\r").replace("\n", "\r").encode("utf-16-le")
    post = _win32.api().user32.PostMessageW
    for index in range(0, len(encoded), 2):
        post(target, _win32.WM_CHAR, int.from_bytes(encoded[index:index + 2], "little"), 1)
    return {"window": top, "target": target, "characters": len(encoded) // 2}


def press_key(top: int, virtual_key: int) -> Dict[str, Any]:
    """Press and release one key in the focused control of a window, as posted key messages."""
    target = focused_window(top)
    user32 = _win32.api().user32
    scan = user32.MapVirtualKeyW(virtual_key, _win32.MAPVK_VK_TO_VSC) & 0xFF
    lparam = 1 | (scan << 16) | (_EXTENDED_FLAG if virtual_key in _EXTENDED_KEYS else 0)
    user32.PostMessageW(target, _win32.WM_KEYDOWN, virtual_key, lparam)
    user32.PostMessageW(target, _win32.WM_KEYUP, virtual_key, lparam | _KEY_UP_FLAGS)
    return {"window": top, "target": target, "virtual_key": virtual_key}


def window_origin(top: int) -> Tuple[int, int]:
    """The screen position of a window's top-left corner, the origin of its picture's coordinates."""
    rect = _rect_of(top)
    return rect.left, rect.top

