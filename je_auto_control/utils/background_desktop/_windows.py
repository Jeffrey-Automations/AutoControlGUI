"""Windows on a background desktop: list them, and post mouse and keyboard input to them.

Every function here runs on the desktop's own thread (see ``_worker``).
Input goes as posted window messages, never ``SendInput``: ``SendInput`` only
reaches the desktop the user is looking at, which is the point of not using it.
A posted message changes neither the user's cursor nor their keyboard focus.

A posted message changes no input state either, so what a program reads of it
is set for the moment the message is handled, in the program thread's own key
state only (``_with_keys_held``): the modifiers of a chord, and the mouse
button of a click while its button-down is handled (Tk makes its ButtonPress
from ``GetKeyState``). A click outside a window's client area (its title bar,
the caption buttons, a menu bar or a scroll bar) goes as the non-client
message the window's own hit test names, and a caption button as the system
command it stands for.
"""
import ctypes
import sys
import threading
from ctypes import wintypes
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from je_auto_control.utils.background_desktop import _win32
from je_auto_control.utils.background_desktop._worker import check_wanted
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

if sys.platform != "win32":
    raise ImportError("background desktops need Windows")

#: Mouse buttons: (down, up, double-click) messages and the ``MK_*`` flag held while down.
MOUSE_BUTTONS: Dict[str, Tuple[int, int, int, int]] = {
    "left": (0x0201, 0x0202, 0x0203, 0x0001),
    "right": (0x0204, 0x0205, 0x0206, 0x0002),
    "middle": (0x0207, 0x0208, 0x0209, 0x0010),
}
#: The same buttons' non-client (down, up, double-click) messages, and the virtual key a program reads for each.
_NC_BUTTONS: Dict[str, Tuple[int, int, int]] = {"left": (0x00A1, 0x00A2, 0x00A3), "right": (0x00A4, 0x00A5, 0x00A6),
                                                "middle": (0x00A7, 0x00A8, 0x00A9)}
_BUTTON_KEYS: Dict[str, int] = {"left": 0x01, "right": 0x02, "middle": 0x04}
#: How far aside (pixels) the move between a click's down and up goes: see ``_released``.
_NUDGE = 1
_WM_NCHITTEST = 0x0084
_WM_SYSCOMMAND = 0x0112
_HIT_WAIT_MS = 2000
#: Hit-test codes (``WM_NCHITTEST``): the client area and what is no part of the window count as client.
_HTCLIENT = 1
_CLIENT_CODES = frozenset({_HTCLIENT, 0, -1, -2})
_HTCAPTION, _HTSYSMENU = 2, 3
#: The caption buttons, by hit code: their name and the system command a click on each is.
_SC_RESTORE, _SC_MAXIMIZE = 0xF120, 0xF030
_CAPTION_BUTTONS: Dict[int, Tuple[str, int]] = {8: ("minimize", 0xF020), 9: ("maximize", _SC_MAXIMIZE),
                                                20: ("close", 0xF060)}
#: Non-client parts a single click presses nothing on (it would start a move or a resize): nothing is posted.
_DRAG_ONLY = frozenset({_HTCAPTION} | set(range(10, 19)))
_AREA_NAMES = {_HTCAPTION: "caption", _HTSYSMENU: "system menu", 5: "menu bar", 6: "horizontal scroll bar",
               7: "vertical scroll bar"}
#: Keys whose scan code is an extended one (bit 24 of a key message's ``lParam``).
_EXTENDED_KEYS = frozenset({0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D,
                            0x6F, 0x90, 0xA3, 0xA5})
_KEY_UP_FLAGS = (1 << 30) | (1 << 31)
_EXTENDED_FLAG = 1 << 24
_MAX_CHILD_DEPTH = 32
_CONTEXT_FLAG = 1 << 29                              # a key message's "Alt is down" bit
_KEY_DOWN_BIT = 0x80
#: The longest one empty message waits for an answer while draining a thread's posted messages.
_CHORD_WAIT_MS = 2000
#: Extra empty messages sent when draining: for what handling the counted ones posted in turn.
_DRAIN_SLACK = 3
#: The most empty messages one drain sends, however many were counted.
_DRAIN_LIMIT = 5000
#: How long a window is given to answer an empty message before it counts as not answering.
_ANSWER_WAIT_MS = 500
#: A modifier's name and the keys marked held for it (the generic code and the left-hand one).
MODIFIERS: Dict[str, Tuple[int, ...]] = {"ctrl": (0x11, 0xA2), "shift": (0x10, 0xA0), "alt": (0x12, 0xA4),
                                         "win": (0x5B,)}
#: Every modifier key's code, both hands: none is ever left marked held in a program's keyboard state.
_ALL_MODIFIER_KEYS = (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C)
#: How many windows' last clicked control one session remembers; past it the oldest is forgotten.
CLICKED_LIMIT = 256
_GWL_EXSTYLE = -20
_WS_POPUP, _WS_CAPTION = 0x80000000, 0x00C00000
#: Extended styles of a window that is not made to be activated: topmost, tool window, no-activate.
_PASSING_STYLES = 0x00000008 | 0x00000080 | 0x08000000


class _InputState(threading.local):
    """What a session remembers of the input it sent, kept by its own thread and seen by no other session."""

    def __init__(self) -> None:
        #: Messages posted to each of the programs' threads and not yet known to be handled.
        self.pending: Dict[int, int] = {}
        #: The child window each top-level window was last clicked in: where typing goes when Windows reports
        #: no keyboard focus inside it, as for a window never activated (off-screen mode).
        self.clicked_in: Dict[int, int] = {}


_state = _InputState()


def last_clicked(top: int) -> Optional[int]:
    """The child window of ``top`` this session last clicked in, if it did."""
    return _state.clicked_in.get(top)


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


def _hit_test(hwnd: int, screen: wintypes.POINT) -> int:
    """What part of ``hwnd`` a screen point is on, as its own ``WM_NCHITTEST`` answers (client if it does not)."""
    answer = wintypes.DWORD()
    if not _win32.api().user32.SendMessageTimeoutW(hwnd, _WM_NCHITTEST, 0, _make_lparam(screen.x, screen.y),
                                                   _win32.SMTO_ABORTIFHUNG, _HIT_WAIT_MS, ctypes.byref(answer)):
        return _HTCLIENT
    return ctypes.c_int16(answer.value & 0xFFFF).value


def _pressed_while(target: int, button: str, post: Callable[[], None]) -> None:
    """Post a button-down with the button marked held in the target thread's key state, as a real press is."""
    try:
        _with_keys_held(target, (_BUTTON_KEYS[button],), post)
    except BackgroundDesktopError:      # a thread whose input cannot be joined still gets the message
        post()


def _released(target: int, point: wintypes.POINT, up: int, held: int) -> None:
    """Post the button-up behind a one-pixel move with the button still held, the two queued together.

    A window that asks to hear when the mouse leaves it (``TrackMouseEvent``, as Qt does on the next mouse
    message once it has heard of a leave) is told at once that it has left: the real cursor is on no
    window of this desktop. That leave is queued while the button-down is handled, ahead of a button-up
    posted afterwards, and a Qt menu that hears it forgets the item it was pressed on, so the release only
    closes it. The move brings the pointer back over the item first (one pixel aside, since Qt drops a
    move to where the pointer already is), and the leave it starts in turn queues behind the up.
    """
    nudge = -_NUDGE if point.x >= _NUDGE else _NUDGE
    _post(target, _win32.WM_MOUSEMOVE, held, _make_lparam(point.x + nudge, point.y))
    _post(target, up, 0, _make_lparam(point.x, point.y))


def _client_click(top: int, target: int, point: wintypes.POINT, button: str, double: bool) -> None:
    lparam = _make_lparam(point.x, point.y)
    down, up, double_click, held = MOUSE_BUTTONS[button]
    clicked = _state.clicked_in
    clicked.pop(top, None)                                  # last in, so the oldest stays first
    if len(clicked) >= CLICKED_LIMIT:
        del clicked[next(iter(clicked))]
    clicked[top] = target
    _post(target, _win32.WM_MOUSEMOVE, 0, lparam)
    _pressed_while(target, button, lambda: _post(target, down, held, lparam))
    _released(target, point, up, held)
    if double:
        _pressed_while(target, button, lambda: _post(target, double_click, held, lparam))
        _released(target, point, up, held)


def _caption_command(top: int, code: int, button: str, double: bool) -> Optional[Tuple[str, int]]:
    """The system command a click on the caption is, when it is one: a caption button, or a double click."""
    if button != "left":
        return None
    if code in _CAPTION_BUTTONS:
        name, command = _CAPTION_BUTTONS[code]
    elif double and code == _HTCAPTION:
        name, command = "maximize", _SC_MAXIMIZE
    elif double and code == _HTSYSMENU:
        name, command = _CAPTION_BUTTONS[20]
    else:
        return None
    if command == _SC_MAXIMIZE and _win32.api().user32.IsZoomed(top):
        return "restore", _SC_RESTORE
    return name, command


def _non_client_click(top: int, target: int, code: int, screen: wintypes.POINT, button: str,
                      double: bool) -> Dict[str, Any]:
    """A click outside the client area: the caption buttons' system command, or the non-client messages."""
    area = _AREA_NAMES.get(code, f"non-client {code}")
    command = _caption_command(top, code, button, double)
    if command is not None:
        _post(top, _WM_SYSCOMMAND, command[1], _make_lparam(screen.x, screen.y))
        return {"area": area if code not in _CAPTION_BUTTONS else f"{command[0]} button", "command": command[0]}
    if code in _DRAG_ONLY:
        return {"area": area, "command": None}
    down, up, double_click = _NC_BUTTONS[button]
    lparam = _make_lparam(screen.x, screen.y)
    _post(target, down, code, lparam)
    _post(target, up, code, lparam)
    if double:
        _post(target, double_click, code, lparam)
        _post(target, up, code, lparam)
    return {"area": area, "command": None}


def click(top: int, x: int, y: int, button: str = "left", double: bool = False) -> Dict[str, Any]:
    """Click at (``x``, ``y``) of a window's own picture (its top-left corner is 0, 0), by posted messages.

    The button is marked held in the program thread's key state while its button-down is handled. A point
    outside the client area goes as that area's non-client click (the result names the ``area``), a caption
    button as its system command (``command``: ``close``, ``minimize``, ``maximize`` or ``restore``).
    """
    if button not in MOUSE_BUTTONS:
        raise BackgroundDesktopError(f"unknown mouse button {button!r}; use one of {sorted(MOUSE_BUTTONS)}")
    rect = _rect_of(top)
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if not (0 <= x < width and 0 <= y < height):
        raise BackgroundDesktopError(f"({x}, {y}) is outside the window's {width}x{height} picture")
    scale = _win32.logical_scale(top)
    with _win32.window_dpi(top):
        return _click_in_its_units(top, round(x * scale), round(y * scale), button, double)


def _click_in_its_units(top: int, x: int, y: int, button: str, double: bool) -> Dict[str, Any]:
    """Click at (``x``, ``y``) of a window in the window's own units, on a thread as DPI aware as the window is.

    Windows converts the point inside a mouse message, sent or posted, between two threads of different DPI
    awareness. Scaled here as well, a click on a program at 125 % landed a fifth short of where it was aimed,
    and one on its title bar was taken for the client area. Between threads that agree nothing is converted.
    """
    rect = _rect_of(top)
    screen = wintypes.POINT(rect.left + x, rect.top + y)
    target = _deepest_child(top, screen.x, screen.y)
    code = _hit_test(target, screen)
    check_wanted()
    if code not in _CLIENT_CODES:
        result = _non_client_click(top, target, code, screen, button, double)
        return {"window": top, "target": target, "button": button, "double": double, **result}
    point = _client_point(target, screen.x, screen.y)
    _tell_it_has_the_focus(top)
    _client_click(top, target, point, button, double)
    return {"window": top, "target": target, "client": [point.x, point.y], "button": button, "double": double}


def _keyboard_focus(top: int) -> int:
    """The window that holds the keyboard focus of ``top``'s thread, or 0."""
    info = _win32.GuiThreadInfo()
    info.cbSize = ctypes.sizeof(info)
    thread_id, _pid = _process_of(top)
    return int(info.hwndFocus or 0) if _win32.api().user32.GetGUIThreadInfo(thread_id, ctypes.byref(info)) else 0


def _is_passing(top: int) -> bool:
    """Whether a window is a menu, a drop-down list or a tip: no caption, and not made to be activated."""
    read = _win32.api().user32.GetWindowLongPtrW
    style = read(top, _win32.GWL_STYLE)
    return bool(style & _WS_POPUP and style & _WS_CAPTION != _WS_CAPTION and read(top, _GWL_EXSTYLE) & _PASSING_STYLES)


def _tell_it_has_the_focus(top: int) -> None:
    """Post ``WM_SETFOCUS`` to a window about to be clicked whose thread has no focus, as a real click brings it.

    An off-screen window is never activated. A Qt program that believes none of its windows has the focus
    takes the foreground for each menu it opens; handed back to the user, that closed the menu at once.
    """
    if not _keyboard_focus(top) and not _is_passing(top):
        _post(top, _win32.WM_SETFOCUS, 0, 0)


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
    holder = _keyboard_focus(top)
    if holder and _inside(top, holder):
        return holder
    clicked = last_clicked(top)
    target = clicked if clicked is not None and _inside(top, clicked) else top
    _post(target, _win32.WM_SETFOCUS, 0, 0)
    return target


def type_text(top: int, text: str) -> Dict[str, Any]:
    """Type ``text`` into the focused control of a window as posted ``WM_CHAR`` messages (UTF-16 units)."""
    check_wanted()
    target = focused_window(top)
    encoded = text.replace("\r\n", "\r").replace("\n", "\r").encode("utf-16-le")
    post = _post
    for index in range(0, len(encoded), 2):
        post(target, _win32.WM_CHAR, int.from_bytes(encoded[index:index + 2], "little"), 1)
    return {"window": top, "target": target, "characters": len(encoded) // 2}


def _post_key(target: int, virtual_key: int, alt_held: bool) -> None:
    user32 = _win32.api().user32
    scan = user32.MapVirtualKeyW(virtual_key, _win32.MAPVK_VK_TO_VSC) & 0xFF
    lparam = 1 | (scan << 16) | (_EXTENDED_FLAG if virtual_key in _EXTENDED_KEYS else 0)
    down, up = (_win32.WM_SYSKEYDOWN, _win32.WM_SYSKEYUP) if alt_held else (_win32.WM_KEYDOWN, _win32.WM_KEYUP)
    if alt_held:
        lparam |= _CONTEXT_FLAG
    _post(target, down, virtual_key, lparam)
    _post(target, up, virtual_key, lparam | _KEY_UP_FLAGS)


def _post(hwnd: int, message: int, wparam: int, lparam: int) -> None:
    """Post a message, counting it against its thread for :func:`drain`."""
    _win32.api().user32.PostMessageW(hwnd, message, wparam, lparam)
    thread_id, _pid = _process_of(hwnd)
    _state.pending[thread_id] = _state.pending.get(thread_id, 0) + 1


def drain(hwnd: int) -> None:
    """Return once the window's thread has handled every message posted to it from here.

    A posted message is never acknowledged, but a sent one is handled whenever the thread next fetches
    a message, and each fetch takes at most one posted message off its queue: as many empty messages
    sent one after another as were posted, and a few more for what handling them posted in turn (a
    typed character from a key), leave none of them waiting. Stops early if the program does not answer.
    """
    thread_id, _pid = _process_of(hwnd)
    result = wintypes.DWORD()
    for _ in range(min(_state.pending.pop(thread_id, 0), _DRAIN_LIMIT) + _DRAIN_SLACK):
        if not _win32.api().user32.SendMessageTimeoutW(hwnd, _win32.WM_NULL, 0, 0, _win32.SMTO_ABORTIFHUNG,
                                                       _CHORD_WAIT_MS, ctypes.byref(result)):
            return


def answers(hwnd: int) -> bool:
    """Whether the window's thread handles messages now: ``False`` while it starts, works or hangs."""
    result = wintypes.DWORD()
    return bool(_win32.api().user32.SendMessageTimeoutW(hwnd, _win32.WM_NULL, 0, 0, _win32.SMTO_ABORTIFHUNG,
                                                        _ANSWER_WAIT_MS, ctypes.byref(result)))


def _without_modifiers(state: bytes) -> bytes:
    """A keyboard state with every modifier key marked up, its toggle bit kept."""
    cleared = bytearray(state)
    for key in _ALL_MODIFIER_KEYS:
        cleared[key] &= ~_KEY_DOWN_BIT & 0xFF
    return bytes(cleared)


def _with_keys_held(target: int, held: Sequence[int], post: Callable[[], None]) -> None:
    """Run ``post`` while the target's thread sees ``held`` as pressed.

    A posted key message changes no keyboard state, and a program asks ``GetKeyState`` whether Ctrl is
    down. This thread's input state is joined to the target thread's (``AttachThreadInput``), the keys
    are marked down in that shared state, and put back once the target has handled what was posted.
    Only the two joined threads see it: the keyboard the user types on, and every other program's
    view of it, are unchanged.

    The shared state also carries the real keyboard: a Shift the user holds as the chord is sent would be
    read into it, and put back afterwards would stay held in the program for good, since the program never
    hears that key's release. So every modifier is marked up but those ``held`` while the chord is posted,
    and marked up again when the state is put back; the rest of the state (toggles such as Caps Lock) is
    put back as it was.
    """
    api = _win32.api()
    user32 = api.user32
    mine = api.kernel32.GetCurrentThreadId()
    theirs = user32.GetWindowThreadProcessId(target, None)
    if not user32.AttachThreadInput(mine, theirs, True):
        raise BackgroundDesktopError("could not share the program's keyboard state to hold a modifier")
    try:
        state = (ctypes.c_ubyte * 256)()
        user32.GetKeyboardState(state)
        saved = _without_modifiers(bytes(state))
        state = (ctypes.c_ubyte * 256).from_buffer_copy(saved)
        for key in held:
            state[key] |= _KEY_DOWN_BIT
        drain(target)                     # keys posted earlier must not be read with the modifier held
        user32.SetKeyboardState(state)
        try:
            post()
            drain(target)                 # nor the chord's own key without it
        finally:
            user32.SetKeyboardState((ctypes.c_ubyte * 256).from_buffer_copy(saved))
    finally:
        user32.AttachThreadInput(mine, theirs, False)


def press_key(top: int, virtual_key: int, modifiers: Sequence[int] = ()) -> Dict[str, Any]:
    """Press and release one key in the focused control of a window, as posted key messages, with
    ``modifiers`` (virtual-key codes of Ctrl, Shift, Alt, Win) held for it."""
    check_wanted()
    target = focused_window(top)
    alt_held = _win32.VK_MENU in modifiers
    if modifiers:
        _with_keys_held(target, modifiers, lambda: _post_key(target, virtual_key, alt_held))
    else:
        _post_key(target, virtual_key, False)
    return {"window": top, "target": target, "virtual_key": virtual_key, "modifiers": list(modifiers)}


def window_origin(top: int) -> Tuple[int, int]:
    """The screen position of a window's top-left corner, the origin of its picture's coordinates."""
    rect = _rect_of(top)
    return rect.left, rect.top

