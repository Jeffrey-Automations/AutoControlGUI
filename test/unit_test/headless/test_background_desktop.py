"""Background desktops: sessions, commands and MCP tools on a stand-in desktop, and one live run on Windows.

The live test opens a real hidden desktop, starts a small Tk window there,
types into it, presses keys to save, and checks the user's foreground window
never changed: the promise the feature makes.
"""
import base64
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

    def __init__(self, name=None) -> None:
        _FakeDesktop.created += 1
        self.name = name or f"fake-{_FakeDesktop.created}"
        self.calls = []
        self.closed = False

    def launch(self, argv, working_directory=None):
        self.calls.append(("launch", list(argv), working_directory))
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
    session = sessions.open_background_desktop()["session"]
    assert sessions.background_launch(session, ["app.exe", "--flag"])["pid"] == 42
    assert sessions.list_background_desktops() == [{"session": session, "processes": [
        {"pid": 42, "running": True, "exit_code": None}]}]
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
    fake = sessions._session(session)  # pylint: disable=protected-access  # reason: inspect the stand-in
    assert fake.calls == [("click", "Target", 12, 30, "left", True), ("controls", None, 3, 9)]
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
    for name in ("launch", "click", "type", "key", "close"):
        assert tools[f"ac_background_desktop_{name}"].annotations.destructive
    for name in ("list", "windows", "capture", "controls"):
        assert tools[f"ac_background_desktop_{name}"].annotations.read_only
    session = sessions.open_background_desktop()["session"]
    blocks = tools["ac_background_desktop_capture"].handler(session=session)
    assert [block.type for block in blocks] == ["image", "text"]


def test_elsewhere_than_windows_it_says_why(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    assert desktop.background_desktop_support()["available"] is False
    with pytest.raises(BackgroundDesktopError, match="Windows"):
        desktop.BackgroundDesktop()


@pytest.mark.skipif(not _WINDOWS, reason="Win32 window choice")
def test_only_a_window_of_the_desktop_is_ever_chosen():
    from je_auto_control.utils.background_desktop._windows import choose_window
    listed = [{"window": 5, "title": ""}, {"window": 9, "title": "Editor - notes"}]
    assert choose_window(listed, None) == 9
    assert choose_window(listed, "editor") == 9
    assert choose_window(listed, "5") == 5
    with pytest.raises(BackgroundDesktopError):
        choose_window(listed, 1234)              # a handle of some other desktop
    with pytest.raises(BackgroundDesktopError):
        choose_window([], None)


@pytest.mark.skipif(not _WINDOWS, reason="PrintWindow capture")
def test_a_single_colour_client_area_is_blank():
    from je_auto_control.utils.background_desktop._capture import is_blank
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


@pytest.mark.skipif(not _WINDOWS, reason="hidden desktops are a Windows feature")
def test_an_application_on_a_background_desktop_is_driven_without_the_users_focus(tmp_path):
    pytest.importorskip("tkinter")
    if subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                      capture_output=True, timeout=30).returncode != 0:
        pytest.skip("this interpreter's Tk does not start")
    script, saved = tmp_path / "target.py", tmp_path / "saved.txt"
    script.write_text(_TK_TARGET, encoding="utf-8")
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    foreground = user32.GetForegroundWindow()
    with desktop.BackgroundDesktop() as hidden:
        hidden.launch([sys.executable, str(script), str(saved)])
        window = _poll(lambda: next((w for w in hidden.windows() if w["title"] == "ac-background-desktop-test"),
                                    None))
        assert window, hidden.windows()
        time.sleep(0.5)
        picture = hidden.capture(window["window"])
        assert not picture.blank and picture.image.size == tuple(window["rect"][2:])
        assert any(control["role"] == "window" for control in hidden.controls(window["window"], max_depth=1))
        hidden.type_text(window["window"], "typed unseen")
        hidden.press_key(window["window"], "tab")
        hidden.press_key(window["window"], "space")
        assert _poll(lambda: saved.exists() and saved.read_text(encoding="utf-8")) == "typed unseen"
    assert hidden.closed
    assert user32.GetForegroundWindow() == foreground
