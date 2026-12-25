"""Background desktops: sessions, commands and MCP tools on a stand-in desktop, and one live run on Windows.

The live test opens a real hidden desktop, starts a small Tk window there,
types into it, presses keys to save, and checks the foreground was never the
program's: the promise the feature makes. What the user does meanwhile is theirs.
"""
import base64
import importlib.util
import ctypes
import io
import os
import subprocess  # nosec B404  # reason: the live test starts this interpreter on a literal script
import sys
import time

import pytest
from PIL import Image

from je_auto_control.utils.background_desktop import commands, desktop, sessions
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

_WINDOWS = sys.platform == "win32"
#: UI Automation needs comtypes (the [accessibility] extra); the live tests read controls only with it.
_UIA = importlib.util.find_spec("comtypes") is not None


class _FakeCapture:
    def __init__(self, blank: bool = False) -> None:
        self.image = Image.new("RGB", (40, 30), (10, 20, 30))
        self.blank = blank

    def describe(self) -> dict:
        return {"window": 7, "width": 40, "height": 30, "rect": [0, 0, 40, 30], "client_rect": [0, 0, 40, 30],
                "blank": self.blank}


class _FakeDesktop:
    """Records what it is asked; stands in for a real hidden desktop."""

    created = 0
    status = "ready"

    def __init__(self, name=None, mode="hidden", wake_display=False) -> None:
        _FakeDesktop.created += 1
        self.name = name or f"fake-{_FakeDesktop.created}"
        self.mode = mode
        self.calls = []
        self.closed = False

    def launch(self, argv, working_directory=None, chromium=False, electron=False, unmodified=False):
        self.calls.append(("launch", list(argv), working_directory, chromium, electron))
        return {"pid": 42, "argv": list(argv), "desktop": self.name}

    def processes(self):
        return [{"pid": 42, "running": True, "exit_code": None}]

    def windows(self):
        return [{"window": 7, "title": "Target", "class_name": "X", "pid": 42, "rect": [0, 0, 40, 30]}]

    def capture(self, window):
        self.calls.append(("capture", window))
        return _FakeCapture()

    def click(self, window, x, y, button, double):
        self.calls.append(("click", window, x, y, button, double))
        return {"window": 7}

    def type_text(self, window, text):
        self.calls.append(("type", window, text))
        return {"window": 7, "characters": len(text)}

    def press_key(self, window, key):
        self.calls.append(("key", window, key))
        return {"window": 7, "key": key}

    def set_text(self, window, x, y, text):
        self.calls.append(("set_text", window, x, y, text))
        return {"done": "set_text"}

    def invoke(self, window, x, y):
        self.calls.append(("invoke", window, x, y))
        return {"done": "invoke"}

    def controls(self, window, max_depth, max_nodes):
        self.calls.append(("controls", window, max_depth, max_nodes))
        return [{"depth": 0, "role": "window", "name": "Target"}]

    def close(self):
        self.closed = True
        return {"desktop": self.name, "closed": True, "launched": 1}


@pytest.fixture
def fake_sessions(monkeypatch):
    monkeypatch.setattr(sessions, "BackgroundDesktop", _FakeDesktop)
    sessions.close_all_background_desktops()
    yield
    sessions.close_all_background_desktops()


def test_a_session_is_opened_used_and_closed_by_name(fake_sessions):
    opened = sessions.open_background_desktop(mode="offscreen")
    session = opened["session"]
    assert opened["mode"] == "offscreen"
    assert sessions.background_launch(session, ["app.exe", "--flag"])["pid"] == 42
    assert sessions.list_background_desktops() == [
        {"session": session, "mode": "offscreen", "status": "ready",
         "processes": [{"pid": 42, "running": True, "exit_code": None}]}]
    assert sessions.close_background_desktop(session)["closed"] is True
    assert sessions.list_background_desktops() == []
    with pytest.raises(BackgroundDesktopError):
        sessions.background_windows(session)


def test_open_refuses_a_name_in_use_and_more_than_the_limit(fake_sessions):
    sessions.open_background_desktop("same")
    with pytest.raises(BackgroundDesktopError):
        sessions.open_background_desktop("same")
    for _ in range(sessions.MAX_SESSIONS - 1):
        sessions.open_background_desktop()
    with pytest.raises(BackgroundDesktopError):
        sessions.open_background_desktop()


def test_capture_saves_a_png_and_returns_it_encoded(fake_sessions, tmp_path):
    session = sessions.open_background_desktop()["session"]
    target = tmp_path / "shot.png"
    result = sessions.background_capture(session, "Target", str(target), include_image=True)
    assert result["file_path"] == os.path.realpath(target)
    assert Image.open(target).size == (40, 30)
    assert Image.open(io.BytesIO(base64.b64decode(result["png_base64"]))).size == (40, 30)
    with pytest.raises(BackgroundDesktopError):
        sessions.background_capture(session, None, str(tmp_path / "missing" / "shot.png"))


def test_commands_coerce_their_json_arguments(fake_sessions):
    session = commands.ac_open()["session"]
    commands.ac_click(session, "12", 30.0, window="Target", double=1)
    commands.ac_controls(session, max_depth="3", max_nodes=9)
    commands.ac_set_text(session, "4", 5, "hi")
    commands.ac_invoke(session, 6, "7", window="Target")
    commands.ac_launch(session, ["browser.exe"], chromium=1)
    commands.ac_launch(session, ["app.exe", "--x"], electron="yes")
    fake = sessions._session(session)  # pylint: disable=protected-access  # reason: inspect the stand-in
    assert fake.calls == [("click", "Target", 12, 30, "left", True), ("controls", None, 3, 9),
                          ("set_text", None, 4, 5, "hi"), ("invoke", "Target", 6, 7),
                          ("launch", ["browser.exe"], None, True, False),
                          ("launch", ["app.exe", "--x"], None, False, True)]
    with pytest.raises(BackgroundDesktopError):
        commands.ac_launch(session, "notepad.exe --one-string")


def test_every_command_is_registered_with_the_executor():
    from je_auto_control.utils.executor.action_executor import executor
    known = set(executor.known_commands())
    assert set(commands.executor_handlers()) <= known
    assert executor.execute_action([["AC_background_desktop_list"]])


def test_mcp_tools_mark_what_acts_as_destructive(fake_sessions):
    from je_auto_control.utils.mcp_server.tools import build_default_tool_registry
    tools = {tool.name: tool for tool in build_default_tool_registry(read_only=False, aliases=False)}
    for name in ("launch", "click", "type", "key", "close", "set_text", "invoke"):
        assert tools[f"ac_background_desktop_{name}"].annotations.destructive
    for name in ("list", "windows", "capture", "controls"):
        assert tools[f"ac_background_desktop_{name}"].annotations.read_only
    session = sessions.open_background_desktop()["session"]
    blocks = tools["ac_background_desktop_capture"].handler(session=session)
    assert [block.type for block in blocks] == ["image", "text"]


@pytest.mark.skipif(not _WINDOWS, reason="Win32 desktops")
def test_an_unknown_mode_is_refused():
    with pytest.raises(BackgroundDesktopError, match="mode"):
        desktop.BackgroundDesktop(mode="elsewhere")


def test_where_there_is_no_background_desktop_it_says_why(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    assert desktop.background_desktop_support()["available"] is False
    with pytest.raises(BackgroundDesktopError, match="Windows, or Linux with Xvfb"):
        desktop.BackgroundDesktop()


def test_only_a_window_of_the_desktop_is_ever_chosen():
    from je_auto_control.utils.background_desktop._choose import choose_window
    listed = [{"window": 5, "title": ""}, {"window": 9, "title": "Editor - notes"}]
    assert choose_window(listed, None) == 9
    assert choose_window(listed, "editor") == 9
    assert choose_window(listed, "5") == 5
    with pytest.raises(BackgroundDesktopError):
        choose_window(listed, 1234)              # a handle of some other desktop
    with pytest.raises(BackgroundDesktopError):
        choose_window([], None)


@pytest.mark.skipif(not _WINDOWS, reason="Windows key codes")
def test_a_chord_is_its_modifiers_and_its_key():
    from je_auto_control.utils.background_desktop._windows import MODIFIERS
    held, key = desktop._chord("Ctrl+Shift+Tab")
    assert held == MODIFIERS["ctrl"] + MODIFIERS["shift"]
    assert key == desktop._virtual_key("tab")
    assert desktop._chord("enter") == ((), desktop._virtual_key("enter"))
    with pytest.raises(BackgroundDesktopError, match="not a modifier"):
        desktop._chord("q+s")


@pytest.mark.skipif(not _WINDOWS, reason="WTS session flags")
def test_the_session_lock_flag_is_read_past_the_records_padding():
    import struct
    from je_auto_control.utils.background_desktop._screen import lock_flag_locked
    record = struct.pack("<iiiii", 1, 0, 1, 0, 0)                 # Level, padding, SessionId, State, Flags
    assert lock_flag_locked(record) is True
    assert lock_flag_locked(record[:16] + struct.pack("<i", 1)) is False
    assert lock_flag_locked(record[:16] + struct.pack("<i", -1)) is None
    assert lock_flag_locked(b"short") is None


def test_a_blank_capture_says_why():
    from je_auto_control.utils.mcp_server.tools._background_desktop import _blank_hint
    assert "mode=offscreen" in _blank_hint(None)
    assert "created while locked" in _blank_hint({"display": "on", "session_locked": True})
    assert "wake_display" in _blank_hint({"display": "off", "session_locked": False})


def test_a_single_colour_client_area_is_blank():
    from je_auto_control.utils.background_desktop._picture import is_blank
    image = Image.new("RGB", (50, 40), (255, 255, 255))
    assert is_blank(image, (5, 20, 40, 15))
    image.putpixel((10, 25), (0, 0, 0))
    assert not is_blank(image, (5, 20, 40, 15))


_TK_TARGET = '''
import sys, tkinter as tk
root = tk.Tk(); root.title("ac-background-desktop-test"); root.geometry("320x120+40+40")
entry = tk.Entry(root); entry.pack(); entry.focus_set()
def save():
    open(sys.argv[1], "w", encoding="utf-8").write(entry.get()); root.destroy()
tk.Button(root, text="Save", command=save).pack()
entry.bind("<Return>", lambda _event: save())
root.bind("<Control-s>", lambda _event: save())
root.after(20000, root.destroy); root.mainloop()
'''


def _poll(read, seconds: float = 15.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = read()
        if value:
            return value
        time.sleep(0.1)
    return read()


def _foreground_owner() -> int:
    """The process whose window the user has in front now."""
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    owner = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(ctypes.c_void_p(user32.GetForegroundWindow()), ctypes.byref(owner))
    return owner.value


@pytest.mark.skipif(not _WINDOWS, reason="hidden desktops are a Windows feature")
def test_an_application_on_a_background_desktop_is_driven_without_the_users_focus(tmp_path):
    pytest.importorskip("tkinter")
    if subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                      capture_output=True, timeout=30).returncode != 0:
        pytest.skip("this interpreter's Tk does not start")
    script, saved = tmp_path / "target.py", tmp_path / "saved.txt"
    script.write_text(_TK_TARGET, encoding="utf-8")
    in_front = set()
    with desktop.BackgroundDesktop() as hidden:
        hidden.launch([sys.executable, str(script), str(saved)])
        window = _poll(lambda: in_front.add(_foreground_owner()) or next(
            (w for w in hidden.windows() if w["title"] == "ac-background-desktop-test"), None))
        assert window, hidden.windows()
        programs = {window["pid"], *(entry["pid"] for entry in hidden.processes())}
        time.sleep(0.5)
        picture = hidden.capture(window["window"])
        assert not picture.blank
        assert picture.image.size == tuple(window["rect"][2:])
        if _UIA:
            assert any(control["role"] == "window" for control in hidden.controls(window["window"], max_depth=1))
        hidden.type_text(window["window"], "typed unseen")
        hidden.press_key(window["window"], "ctrl+s")             # Ctrl held in the program's own key state
        assert _poll(lambda: in_front.add(_foreground_owner()) or (
            saved.exists() and saved.read_text(encoding="utf-8"))) == "typed unseen"
    assert hidden.closed
    assert not in_front & programs


def _parked_past_the_screens(hwnd: int) -> bool:
    """Whether a window lies wholly right of every screen, both measured in physical pixels."""
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    previous = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    try:
        rect = wintypes.RECT()
        user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect))
        return rect.left >= user32.GetSystemMetrics(76) + user32.GetSystemMetrics(78)
    finally:
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(previous))


@pytest.mark.skipif(not _WINDOWS, reason="off-screen parking is a Windows feature")
def test_off_screen_mode_parks_the_window_past_the_screens_and_keeps_no_focus(tmp_path):
    pytest.importorskip("tkinter")
    if subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                      capture_output=True, timeout=30).returncode != 0:
        pytest.skip("this interpreter's Tk does not start")
    script, saved = tmp_path / "target.py", tmp_path / "saved.txt"
    script.write_text(_TK_TARGET, encoding="utf-8")
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    with desktop.BackgroundDesktop(mode="offscreen") as parked:
        assert "--force-renderer-accessibility" in parked.chromium_flags()
        assert any(flag.startswith("--window-position=") for flag in parked.chromium_flags())
        assert set(parked.screen_state()) == {"display", "session_locked", "composed"}
        argv, pages, profile = parked._chromium_argv(  # pylint: disable=protected-access  # reason: no browser here
            ["browser.exe", "--flag", "https://example.test/"])
        assert pages == ["https://example.test/"]
        assert "--no-startup-window" in argv
        assert "--flag" in argv
        assert f"--user-data-dir={profile}" in argv   # or a running browser takes it
        assert os.path.isdir(profile)
        app_argv = parked._electron_argv(["app.exe", "--app-flag", "file.txt"])  # pylint: disable=protected-access
        assert app_argv[:3] == ["app.exe", "--app-flag", "file.txt"]
        assert "--remote-debugging-port=0" in app_argv
        assert "--no-startup-window" not in app_argv                            # an app opens its own windows
        with pytest.raises(BackgroundDesktopError):
            parked.launch(["x.exe"], chromium=True, electron=True)
        pid = parked.launch([sys.executable, str(script), str(saved)])["pid"]
        window = _poll(lambda: next((w for w in parked.windows() if w["title"] == "ac-background-desktop-test"),
                                    None))
        assert window, parked.windows()
        hwnd = window["window"]
        shown = ctypes.c_void_p(hwnd)
        assert _poll(lambda: user32.IsWindowVisible(shown) and not user32.IsIconic(shown))
        assert _poll(lambda: _parked_past_the_screens(hwnd))
        time.sleep(0.5)
        assert not parked.capture(hwnd).blank
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(user32.GetForegroundWindow()), ctypes.byref(owner))
        assert owner.value != pid
        if _UIA:    # the entry is found through UI Automation
            # A window never activated has no keyboard focus: typing goes where the last click went.
            field = next(c for c in parked.controls(hwnd) if c["depth"] >= 2 and c["rect"][2] > 100
                         and 10 < c["rect"][3] < 40 and c["role"] in ("pane", "edit"))
            parked.click(hwnd, *field["center"])
            parked.type_text(hwnd, "parked")
            parked.press_key(hwnd, "enter")
            assert _poll(lambda: saved.exists() and saved.read_text(encoding="utf-8")) == "parked"
    assert not os.path.exists(profile)


@pytest.mark.skipif(sys.platform != "win32", reason="UI Automation is Windows'")
def test_a_control_read_that_cannot_be_made_is_this_modules_error(monkeypatch):
    """Without comtypes, or when a program does not answer UI Automation, whoever asked is told: the helper
    process of a managed task used to end on it without a word."""
    from je_auto_control.utils.accessibility.backends import windows_automation
    from je_auto_control.utils.background_desktop import _controls

    def missing():
        raise ImportError("No module named 'comtypes'")

    monkeypatch.setattr(windows_automation, "enter_apartment", lambda: None)
    monkeypatch.setattr(windows_automation, "import_comtypes_client", missing)
    for read in (lambda: _controls.read_controls(1, (0, 0), 3, 9),
                 lambda: _controls.act_on_control(1, (0, 0), (5, 5), None)):
        with pytest.raises(BackgroundDesktopError, match="needs comtypes: pip install"):
            read()

    class _Busy:
        ControlViewWalker = None

        @staticmethod
        def ElementFromHandle(_hwnd):  # noqa: N802  # reason: UI Automation's name
            raise OSError("the provider timed out")

    monkeypatch.setattr(_controls, "_automation", lambda: (_Busy(), None, (OSError,)))
    with pytest.raises(BackgroundDesktopError, match="could not reach the window's controls"):
        _controls.read_controls(1, (0, 0), 3, 9)
