"""Posted input on a background desktop as a toolkit reads it: Tk's clicks, the title bar, Qt's shortcuts
and menus.

The unit tests check which messages a click becomes, with the posting stood
in for. The live tests start small Tk and Qt programs on a real hidden (or
off-screen) desktop: a Tk button pressed by a posted click (Tk reads the mouse
button's state through ``GetKeyState``), a window's title bar and its close
button, Qt's window shortcuts reached by posted keys, and the items of Qt's
popup menus (a ``QMenu`` hears a leave between the press and the release,
since the real cursor is on no window of the desktop). Each watches the user's
foreground window the whole time: it must never be one of the program's.
"""
import ctypes
import os
import importlib.util
import subprocess  # nosec B404  # reason: the live tests start this interpreter on a literal script
import sys
import threading
import time

import pytest

_WINDOWS = sys.platform == "win32"
pytestmark = pytest.mark.skipif(not _WINDOWS, reason="posted Win32 input")

if _WINDOWS:
    from je_auto_control.utils.background_desktop import _windows, desktop


# --- a click outside the client area -------------------------------------

@pytest.fixture
def posted(monkeypatch):
    sent = []
    monkeypatch.setattr(_windows, "_post", lambda hwnd, message, wparam, lparam: sent.append((hwnd, message, wparam)))
    return sent


@pytest.mark.parametrize("code, command, name", [(20, 0xF060, "close"), (8, 0xF020, "minimize"),
                                                  (9, 0xF030, "maximize")])
def test_a_caption_button_is_its_system_command(posted, code, command, name):
    point = _windows.wintypes.POINT(100, 10)
    result = _windows._non_client_click(0, 0, code, point, "left", False)  # pylint: disable=protected-access
    assert result == {"area": f"{name} button", "command": name}
    assert posted == [(0, 0x0112, command)]


def test_the_caption_presses_nothing_once_and_maximizes_on_a_double_click(posted):
    point = _windows.wintypes.POINT(100, 10)
    single = _windows._non_client_click(0, 0, 2, point, "left", False)  # pylint: disable=protected-access
    assert single == {"area": "caption", "command": None}
    assert not posted
    double = _windows._non_client_click(0, 0, 2, point, "left", True)  # pylint: disable=protected-access
    assert double["command"] == "maximize"
    assert posted == [(0, 0x0112, 0xF030)]


def test_a_menu_bar_or_scroll_bar_gets_the_non_client_button_messages(posted):
    point = _windows.wintypes.POINT(100, 40)
    result = _windows._non_client_click(5, 6, 5, point, "left", False)  # pylint: disable=protected-access
    assert result == {"area": "menu bar", "command": None}
    assert posted == [(6, 0x00A1, 5), (6, 0x00A2, 5)]
    posted.clear()
    _windows._non_client_click(5, 6, 7, point, "right", False)  # pylint: disable=protected-access
    assert posted == [(6, 0x00A4, 7), (6, 0x00A5, 7)]


def test_a_border_takes_no_click_and_a_right_click_on_a_caption_button_is_no_command(posted):
    point = _windows.wintypes.POINT(0, 50)
    border = _windows._non_client_click(0, 0, 10, point, "left", False)  # pylint: disable=protected-access
    assert border["command"] is None
    assert not posted
    _windows._non_client_click(0, 0, 20, point, "right", False)  # pylint: disable=protected-access
    assert [message for _hwnd, message, _code in posted] == [0x00A4, 0x00A5]


def test_a_click_queues_its_up_behind_a_move_with_the_button_held(posted, monkeypatch):
    """The leave a toolkit hears after the press must queue behind the up: the move and the up go together."""
    monkeypatch.setattr(_windows, "_pressed_while", lambda _target, _button, post: post())
    _windows._client_click(1, 2, _windows.wintypes.POINT(40, 12), "left", False)  # pylint: disable=protected-access
    assert posted == [(2, 0x0200, 0), (2, 0x0201, 0x0001), (2, 0x0200, 0x0001), (2, 0x0202, 0)]


def test_the_move_between_down_and_up_stays_one_pixel_aside_inside_the_window(monkeypatch):
    sent = []
    monkeypatch.setattr(_windows, "_post", lambda _hwnd, message, _wparam, lparam: sent.append((message, lparam)))
    _windows._released(2, _windows.wintypes.POINT(0, 5), 0x0202, 1)  # pylint: disable=protected-access
    _windows._released(2, _windows.wintypes.POINT(30, 5), 0x0202, 1)  # pylint: disable=protected-access
    assert [lparam & 0xFFFF for message, lparam in sent if message == 0x0200] == [1, 29]


# --- a chord's held keys ----------------------------------------------------

class _KeyboardState:
    """Stands in for the joined threads' keyboard state: the user holds Shift, Caps Lock is on."""

    def __init__(self) -> None:
        self.state = bytearray(256)
        self.state[0x10] = self.state[0xA0] = 0x80        # Shift held on the real keyboard
        self.state[0x14] = 0x01                            # Caps Lock toggled on
        self.set_states = []

    def GetKeyboardState(self, buffer):  # noqa: N802  # Win32's name
        ctypes.memmove(buffer, bytes(self.state), 256)
        return 1

    def SetKeyboardState(self, buffer):  # noqa: N802  # Win32's name
        self.state = bytearray(bytes(buffer))
        self.set_states.append(bytes(self.state))
        return 1

    @staticmethod
    def AttachThreadInput(*_args):  # noqa: N802  # Win32's name
        return 1

    @staticmethod
    def GetWindowThreadProcessId(*_args):  # noqa: N802  # Win32's name
        return 7


def test_a_chord_never_leaves_the_real_keyboards_modifiers_held_in_the_program(monkeypatch):
    """A Shift held on the real keyboard as a chord is sent is not read into the program's state, nor left held
    there after: the program would never hear its release and every later key would come with Shift."""
    keyboard = _KeyboardState()
    api = type("Api", (), {"user32": keyboard,
                           "kernel32": type("K", (), {"GetCurrentThreadId": staticmethod(lambda: 3)})()})()
    monkeypatch.setattr(_windows._win32, "api", lambda: api)  # pylint: disable=protected-access
    monkeypatch.setattr(_windows, "drain", lambda _hwnd: None)
    during = []
    _windows._with_keys_held(5, (0x11, 0xA2), lambda: during.append(bytes(keyboard.state)))  # pylint: disable=protected-access
    chord, after = during[0], keyboard.set_states[-1]
    assert chord[0x11] & 0x80 and chord[0xA2] & 0x80                    # Ctrl held for the chord
    assert not chord[0x10] & 0x80 and not chord[0xA0] & 0x80            # the user's Shift is not
    assert not any(after[key] & 0x80 for key in (0x10, 0x11, 0xA0, 0xA2))
    assert chord[0x14] == after[0x14] == 0x01                            # Caps Lock kept


# --- live: a program on a real background desktop -------------------------

class _ForegroundWatch:
    """Samples the user's foreground window from a thread of its own, noting each owner process seen."""

    def __init__(self) -> None:
        self.owners = set()
        self.last = 0
        self._user32 = ctypes.WinDLL("user32")
        self._user32.GetForegroundWindow.restype = ctypes.c_void_p
        self._user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        front = self._user32.GetForegroundWindow()
        #: Whether a window the user can see was in front as the test began: what off-screen mode hands back to.
        self.user_window_in_front = bool(front) and bool(self._user32.IsWindowVisible(ctypes.c_void_p(front)))
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]

    def _run(self) -> None:
        while not self._stop.wait(0.01):
            owner = ctypes.c_ulong()
            self._user32.GetWindowThreadProcessId(self._user32.GetForegroundWindow(), ctypes.byref(owner))
            self.owners.add(owner.value)
            self.last = owner.value

    def __enter__(self) -> "_ForegroundWatch":
        self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._stop.set()
        self._thread.join(5)


#: How long a launched test program may take to show its window: PySide6's first start on a CI runner is slow.
_STARTUP_SECONDS = 60.0
#: How long a posted input may take to show its effect on a loaded CI runner.
_EFFECT_SECONDS = 15.0


#: Starts a program as it starts without a virtual environment: a venv's launcher drops "start minimized".
_INTERPRETER = getattr(sys, "_base_executable", sys.executable)
#: How many times the first input of a test may be posted, and how long each waits for what it does.
_FIRST_TRIES = 3
_FIRST_SECONDS = 5.0


def _first_input(send, took):
    """Post a program's first input until it takes: on a loaded runner a window just shown (and, off-screen, just
    parked) may not take the first one. ``took`` reads the effect; the input is only posted again when it had none."""
    for _ in range(_FIRST_TRIES):
        send()
        found = _poll(took, _FIRST_SECONDS)
        if found:
            return found
    return None


def _kept_the_foreground(watch: _ForegroundWatch, pid: int, mode: str) -> None:
    """The user's foreground: never the program's on a hidden desktop. Off-screen the program runs on the user's own
    desktop and hands the foreground back to the window the user had in front. That is checked on a desktop someone
    uses, not on a CI runner: there no window of a user is in front, and Windows refuses the runner's background
    process the foreground it would hand back, so the program's window keeps it whatever the parker does."""
    if mode == "hidden":
        assert pid not in watch.owners
    elif watch.user_window_in_front and not os.environ.get("GITHUB_ACTIONS"):
        assert watch.last != pid


def _poll(read, seconds: float = 15.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = read()
        if value:
            return value
        time.sleep(0.1)
    return read()


def _window(session, title, seconds: float = 15.0):
    return _poll(lambda: next((entry for entry in session.windows() if entry["title"] == title), None), seconds)


def _lines(path):
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


_TK_CLICKS = '''
import sys, tkinter as tk
log = open(sys.argv[1], "a", encoding="utf-8", buffering=1)
root = tk.Tk(); root.title("ac-tk-click-test"); root.geometry("320x160+40+40")
tk.Button(root, text="Press me", command=lambda: log.write("pressed\\n")).pack(fill="both", expand=True)
root.protocol("WM_DELETE_WINDOW", lambda: (log.write("closing\\n"), root.destroy()))
root.after(120000, root.destroy); root.mainloop()
'''


def _tk_usable() -> bool:
    if importlib.util.find_spec("tkinter") is None:
        return False
    return subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                          capture_output=True, timeout=30).returncode == 0


# --- a window that has only just started ---------------------------------

_PLAIN = '''
import ctypes, time
from ctypes import wintypes
user32 = ctypes.WinDLL("user32")
user32.CreateWindowExW(0, "STATIC", "ac-start-test", 0x10CF0000, 40, 40, 400, 240, None, None, None, None)
message, end = wintypes.MSG(), time.monotonic() + 60
while time.monotonic() < end:
    while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
        user32.DispatchMessageW(ctypes.byref(message))
    time.sleep(0.005)
'''


def test_an_off_screen_window_is_listed_only_once_it_has_its_size(tmp_path):
    """A program's first window starts minimized, a 160 pixels wide stand-in, and is restored a moment later. A click
    worked out from the stand-in's size lands on the real window's title bar, and nothing happens."""
    script = tmp_path / "target.py"
    script.write_text(_PLAIN, encoding="utf-8")
    sizes = []
    with desktop.BackgroundDesktop(mode="offscreen") as session:
        session.launch([_INTERPRETER, str(script)])
        end = time.monotonic() + _STARTUP_SECONDS
        while time.monotonic() < end:
            found = [entry["rect"][2:] for entry in session.windows() if entry["title"] == "ac-start-test"]
            if found and not sizes:
                end = time.monotonic() + 0.7                           # from the first sight of it on
            sizes += found
    assert sizes
    assert sizes == [sizes[-1]] * len(sizes)
    assert sizes[0][1] >= 200


class _Iconic:
    """``IsIconic`` for one window whose state the test sets."""

    def __init__(self) -> None:
        self.now = True

    def IsIconic(self, _hwnd):  # noqa: N802  # Win32's name
        return self.now


def test_a_window_nobody_could_restore_is_listed_as_it_is_in_the_end(monkeypatch):
    """A program that hangs before its window was restored must not hide it, nor one that minimized it itself."""
    from je_auto_control.utils.background_desktop import _offscreen
    user32 = _Iconic()
    monkeypatch.setattr(_offscreen._win32, "api",  # pylint: disable=protected-access
                        lambda: type("Api", (), {"user32": user32})())
    parker = _offscreen.WindowParker.__new__(_offscreen.WindowParker)
    parker._restored, parker._restoring = set(), {}  # pylint: disable=protected-access
    monkeypatch.setattr(parker, "windows", lambda: [5])
    assert parker.settled_windows() == []                                # minimized, and not seen by the hook yet
    parker._restored.add(5)  # pylint: disable=protected-access
    parker._restoring[5] = time.monotonic() + 60  # pylint: disable=protected-access
    user32.now = False
    assert parker.settled_windows() == []                                # restored, and not yet in its place
    parker._restoring[5] = time.monotonic() - 1  # pylint: disable=protected-access
    assert parker.settled_windows() == [5]                               # its program never answered
    parker._restoring.clear()  # pylint: disable=protected-access
    user32.now = True
    assert parker.settled_windows() == [5]                               # minimized by the program, later


# --- a click on a window that was never activated ------------------------

@pytest.mark.parametrize("focus, style, extended, told", [
    (0, 0x00CF0000, 0, True),                                            # an ordinary window, its thread without focus
    (77, 0x00CF0000, 0, False),                                          # its thread has a focus of its own
    (0, 0x80000000, 0, True),                                            # a program without a title bar
    (0, 0x80000000, 0x00000088, False)])                                 # a menu: topmost, a tool window
def test_a_click_tells_a_window_without_the_focus_that_it_has_it(posted, monkeypatch, focus, style, extended, told):
    reader = type("User32", (), {"GetWindowLongPtrW": staticmethod(
        lambda _hwnd, index: extended if index == -20 else style)})
    monkeypatch.setattr(_windows._win32, "api",  # pylint: disable=protected-access
                        lambda: type("Api", (), {"user32": reader})())
    monkeypatch.setattr(_windows, "_keyboard_focus", lambda _top: focus)
    _windows._tell_it_has_the_focus(5)  # pylint: disable=protected-access
    assert posted == ([(5, 0x0007, 0)] if told else [])


# --- a program Windows scales --------------------------------------------

_UNAWARE, _PER_MONITOR_AWARE_V2 = -1, -4


def _awareness(context) -> int:
    ask = ctypes.WinDLL("user32").GetAwarenessFromDpiAwarenessContext
    ask.argtypes = [ctypes.c_void_p]
    return ask(context)


def test_a_click_is_sent_on_a_thread_as_dpi_aware_as_the_window(monkeypatch):
    """Windows converts the point of a mouse message between threads of different DPI awareness, on top of the
    scaling done here. Checked by the awareness itself, so that it holds where no screen is scaled."""
    user32 = _windows._win32.api().user32  # pylint: disable=protected-access
    current = ctypes.WinDLL("user32").GetThreadDpiAwarenessContext
    current.restype = ctypes.c_void_p
    create = ctypes.WinDLL("user32").CreateWindowExW
    create.restype = ctypes.c_void_p
    destroy = ctypes.WinDLL("user32").DestroyWindow
    destroy.argtypes = [ctypes.c_void_p]
    seen = []
    hit_test = _windows._hit_test  # pylint: disable=protected-access
    monkeypatch.setattr(_windows, "_post", lambda *_message: seen.append(_awareness(current())))
    monkeypatch.setattr(_windows, "_hit_test",
                        lambda *point: (seen.append(_awareness(current())), hit_test(*point))[1])
    previous = user32.SetThreadDpiAwarenessContext(_UNAWARE)
    window = create(0, "STATIC", "ac-unaware", 0x00CF0000, 40, 40, 300, 200, None, None, None, None)
    try:
        assert window
        user32.SetThreadDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
        own = _awareness(current())
        _windows.click(window, 60, 100)
        assert len(seen) > 3
        assert set(seen) == {_awareness(user32.GetWindowDpiAwarenessContext(window))}
        assert own not in seen
        assert _awareness(current()) == own                          # and the thread is put back as it was
    finally:
        destroy(window)
        user32.SetThreadDpiAwarenessContext(previous)


_HEARD = '''
import sys, tkinter as tk          # a Python started by hand is not DPI aware: Windows scales its window
log = open(sys.argv[1], "a", encoding="utf-8", buffering=1)
root = tk.Tk(); root.title("ac-heard-test"); root.geometry("400x240+40+40")
area = tk.Frame(root); area.pack(fill="both", expand=True)
area.bind("<ButtonPress-1>", lambda event: log.write(f"{event.x} {event.y}\\n"))
root.after(120000, root.destroy); root.mainloop()
'''


@pytest.mark.parametrize("mode", ["hidden", "offscreen"])
def test_a_click_is_heard_where_it_was_aimed(tmp_path, mode):
    """Far from the corner a point scaled twice is far off, on a computer whose screen is not at 100 %."""
    if not _tk_usable():
        pytest.skip("this interpreter's Tk does not start")
    script, log = tmp_path / "target.py", tmp_path / "log.txt"
    script.write_text(_HEARD, encoding="utf-8")
    with desktop.BackgroundDesktop(mode=mode) as session:
        session.launch([sys.executable, str(script), str(log)])
        assert _window(session, "ac-heard-test", _STARTUP_SECONDS), session.windows()
        time.sleep(0.5)
        window = _window(session, "ac-heard-test")
        width, height = window["rect"][2:]
        sent = []
        assert _first_input(lambda: sent.append(session.click(window["window"], width - 40, height - 40)),
                            lambda: _lines(log)), sent
        assert [int(value) for value in _lines(log)[0].split()] == sent[-1]["client"]
        logical = width * session._thread.call(  # pylint: disable=protected-access
            _windows._win32.logical_scale, window["window"])  # pylint: disable=protected-access
        assert sent[-1]["client"][0] > logical * 0.8


@pytest.mark.parametrize("mode", ["hidden", "offscreen"])
def test_a_posted_click_presses_a_tk_button_and_the_title_bar_buttons_work(tmp_path, mode):
    if not _tk_usable():
        pytest.skip("this interpreter's Tk does not start")
    script, log = tmp_path / "target.py", tmp_path / "log.txt"
    script.write_text(_TK_CLICKS, encoding="utf-8")
    with _ForegroundWatch() as watch, desktop.BackgroundDesktop(mode=mode) as session:
        pid = session.launch([sys.executable, str(script), str(log)])["pid"]
        assert _window(session, "ac-tk-click-test", _STARTUP_SECONDS), session.windows()
        time.sleep(0.5)                                        # off-screen, it is parked a moment after it shows
        window = _window(session, "ac-tk-click-test")
        hwnd, (width, height) = window["window"], window["rect"][2:]
        assert _first_input(lambda: session.click(hwnd, width // 2, height // 2),    # Tk's ButtonPress needs
                            lambda: "pressed" in _lines(log)), _lines(log)            # the button held
        caption = session.click(hwnd, width // 3, 12)
        assert caption["area"] == "caption"
        assert caption["command"] is None
        assert _window(session, "ac-tk-click-test")["rect"] == window["rect"]       # not moved
        assert session.click(hwnd, width // 3, 12, double=True)["command"] == "maximize"
        assert _poll(lambda: _window(session, "ac-tk-click-test")["rect"][2] > width)
        maximized = _window(session, "ac-tk-click-test")["rect"][2]
        assert session.click(hwnd, maximized // 3, 12, double=True)["command"] == "restore"
        assert _poll(lambda: _window(session, "ac-tk-click-test")["rect"][2] == width)
        closed = session.click(hwnd, width - 27, 12)          # the X of the title bar
        assert closed["command"] == "close"
        assert _poll(lambda: "closing" in _lines(log))
        assert _poll(lambda: not any(entry["title"] == "ac-tk-click-test" for entry in session.windows()))
    _kept_the_foreground(watch, pid, mode)


_QT_SHORTCUTS = '''
import os, sys
os.environ.pop("QT_QPA_PLATFORM", None)   # a GUI test of the run may set "offscreen"; real windows are needed
from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QWidget
log = open(sys.argv[1], "a", encoding="utf-8", buffering=1)
app = QApplication(sys.argv)
window = QMainWindow(); window.setWindowTitle("ac-qt-shortcut-test"); window.setCentralWidget(QLabel("map"))
for sequence in ("Ctrl+S", "F5", "Escape", "Alt+X", "Space", "1"):
    QShortcut(QKeySequence(sequence), window, activated=lambda s=sequence: log.write(s + "\\n"))
others = []
def open_other():
    other = QWidget(); other.setWindowTitle("ac-qt-other"); other.resize(200, 100); other.show()
    others.append(other); log.write("other open\\n")
    QTimer.singleShot(800, other.close)
QShortcut(QKeySequence("Ctrl+O"), window, activated=open_other)
window.resize(360, 160); window.move(40, 40); window.show()
QTimer.singleShot(120000, app.quit); app.exec()
'''


@pytest.mark.parametrize("mode", ["hidden", "offscreen"])
def test_posted_keys_reach_qts_window_shortcuts_even_after_another_window_closed(tmp_path, mode):
    """Qt acts on a ``Qt::WindowShortcut`` only for its active window; posted keys must still reach them,
    also once another window of the program has opened and closed and left the thread no active window."""
    if importlib.util.find_spec("PySide6") is None:
        pytest.skip("PySide6 is not installed")
    script, log = tmp_path / "target.py", tmp_path / "log.txt"
    script.write_text(_QT_SHORTCUTS, encoding="utf-8")
    keys = {"ctrl+s": "Ctrl+S", "f5": "F5", "escape": "Escape", "alt+x": "Alt+X", "space": "Space", "1": "1"}
    with _ForegroundWatch() as watch, desktop.BackgroundDesktop(mode=mode) as session:
        pid = session.launch([sys.executable, str(script), str(log)])["pid"]
        window = _window(session, "ac-qt-shortcut-test", _STARTUP_SECONDS)
        assert window, session.windows()
        time.sleep(1.0)
        assert _first_input(lambda: session.press_key(window["window"], "ctrl+s"),
                            lambda: "Ctrl+S" in _lines(log)), _lines(log)
        for key, fired in keys.items():
            session.press_key(window["window"], key)
            assert _poll(lambda fired=fired: fired in _lines(log), _EFFECT_SECONDS), (key, _lines(log))
        session.press_key(window["window"], "ctrl+o")
        assert _poll(lambda: "other open" in _lines(log), _EFFECT_SECONDS)
        assert _poll(lambda: not any(entry["title"] == "ac-qt-other" for entry in session.windows()), _EFFECT_SECONDS)
        before = len(_lines(log))
        session.press_key(window["window"], "f5")
        assert _poll(lambda: _lines(log)[before:] == ["F5"], _EFFECT_SECONDS), _lines(log)
    _kept_the_foreground(watch, pid, mode)


_QT_MENUS = '''
import os, sys
os.environ.pop("QT_QPA_PLATFORM", None)   # a GUI test of the run may set "offscreen"; real windows are needed
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMenu, QPushButton, QSizePolicy, QToolButton, QWidget
log = open(sys.argv[1], "a", encoding="utf-8", buffering=1)
app = QApplication(sys.argv)
window = QWidget(); window.setWindowTitle("ac-qt-menu-test"); layout = QHBoxLayout(window)
grow = (QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
menu = QMenu(window)
for name in ("first", "second", "third"):
    menu.addAction(name, lambda n=name: log.write("exec " + n + "\\n"))
button = QPushButton("Open"); button.setSizePolicy(*grow)
button.clicked.connect(lambda: (log.write(f"focused {app.focusWindow() is not None}\\n"),
                                menu.exec(button.mapToGlobal(button.rect().bottomLeft()))))
tool = QToolButton(); tool.setText("Tool"); tool.setSizePolicy(*grow)
tool.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
drop = QMenu(tool)
for name in ("alpha", "beta"):
    drop.addAction(name, lambda n=name: log.write("tool " + n + "\\n"))
tool.setMenu(drop)
layout.addWidget(button); layout.addWidget(tool)
window.resize(360, 160); window.move(40, 40); window.show()
QTimer.singleShot(120000, app.quit); app.exec()
'''


def _popup_now(session):
    return next((entry for entry in session.windows() if "Popup" in entry["class_name"]), None)


def _pick(session, hwnd, at, row_of):
    """Open a menu by a click at ``at`` of the window, then click the popup's item at ``row_of`` of its height;
    whether the popup closed after. A click that opens nothing is posted again: on a loaded runner a window just
    shown and parked may not take the first one (another click with no popup open cannot close one)."""
    popup = _first_input(lambda: session.click(hwnd, *at), lambda: _popup_now(session))
    assert popup, session.windows()
    width, height = popup["rect"][2:]
    time.sleep(0.3)
    session.click(popup["window"], width // 2, round(height * row_of))
    return _poll(lambda: _popup_now(session) is None, _EFFECT_SECONDS)


@pytest.mark.parametrize("mode", ["hidden", "offscreen"])
def test_a_posted_click_runs_the_item_of_a_qt_popup_menu(tmp_path, mode):
    """A posted click on an item of a ``QMenu``, opened by ``exec()`` or by a tool button, runs its action:
    the leave Qt hears between the press and the release (the real cursor is elsewhere) must not undo it."""
    if importlib.util.find_spec("PySide6") is None:
        pytest.skip("PySide6 is not installed")
    script, log = tmp_path / "target.py", tmp_path / "log.txt"
    script.write_text(f"import sys\nsys.path[:] = {sys.path!r}\n{_QT_MENUS}", encoding="utf-8")
    with _ForegroundWatch() as watch, desktop.BackgroundDesktop(mode=mode) as session:
        pid = session.launch([_INTERPRETER, str(script), str(log)])["pid"]
        window = _window(session, "ac-qt-menu-test", _STARTUP_SECONDS)
        assert window, session.windows()
        hwnd, (width, height) = window["window"], window["rect"][2:]
        time.sleep(1.0)
        assert _pick(session, hwnd, (width // 4, height // 2), 0.5)              # the middle of three items
        assert _poll(lambda: "exec second" in _lines(log), _EFFECT_SECONDS), _lines(log)
        # A Qt program with no focused window takes the foreground for its menu, and loses the menu with it.
        assert "focused True" in _lines(log)
        assert "focused False" not in _lines(log)
        assert _pick(session, hwnd, (width * 3 // 4, height // 2), 0.75)         # the second of two
        assert _poll(lambda: "tool beta" in _lines(log), _EFFECT_SECONDS), _lines(log)
    _kept_the_foreground(watch, pid, mode)
