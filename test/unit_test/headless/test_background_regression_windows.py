"""Background regression runs over all the program's windows, a program that closes, and a model's own verdict.

A stand-in desktop holds the program's windows as coloured rectangles (and
one window of another process, which a run must never picture or touch), so
the composed picture, where input goes, following a window that closed, and
the closed program's picture are checked without a real desktop. The live
tests start small Tk programs on a real hidden desktop: one opens a dialog
whose button a click in the run's picture must reach, the other exits on a
key, and the run keeps its steps and passes its exit check.
"""
import subprocess  # nosec B404  # reason: the live tests start this interpreter on a literal script
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from je_auto_control.utils.agent.agent_loop import AgentBackend, FakeAgentBackend
from je_auto_control.utils.background_regression import (
    BackgroundRegressionError, load_spec, run_background_regression,
)
from je_auto_control.utils.background_desktop._states import holds
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.background_desktop.program_view import CLOSED_PAPER, ProgramView
from je_auto_control.utils.background_desktop.window_tools import BackgroundTools
from je_auto_control.utils.background_regression.recorder import _fitted

_RED, _BLUE, _GREEN = (200, 0, 0), (0, 0, 200), (0, 200, 0)


def _window(handle, title, rect, colour, pid=1, class_name="Window"):
    return {"window": handle, "title": title, "rect": list(rect), "pid": pid, "class_name": class_name,
            "colour": colour}


class _Program:
    """A stand-in desktop: the program's windows (pid 1) and one of another process (pid 2), front first."""

    def __init__(self, *windows) -> None:
        self.listed = list(windows)
        self.calls = []
        self.running = True
        self.closed = False

    def launch(self, argv, working_directory=None, chromium=False, electron=False):
        self.calls.append(("launch", list(argv)))
        return {"pid": 1}

    def windows(self):
        return [{key: value for key, value in entry.items() if key != "colour"} for entry in self.listed]

    def program_windows(self):
        return [entry for entry in self.windows() if entry["pid"] == 1]

    def _entry(self, window):
        entry = next((entry for entry in self.listed if entry["window"] == window), None)
        if entry is None:
            raise BackgroundDesktopError(f"window {window} is gone")
        return entry

    def capture(self, window=None):
        entry = self._entry(window)
        left, top, width, height = entry["rect"]
        return SimpleNamespace(image=Image.new("RGB", (width, height), entry["colour"]), blank=False,
                               rect=(left, top, width, height), window=window,
                               describe=lambda: {"window": window})

    def close_window(self, window):
        self.listed = [entry for entry in self.listed if entry["window"] != window]

    def click(self, window, x, y, button="left", double=False):
        self._entry(window)
        self.calls.append(("click", window, x, y))
        return {"window": window}

    def invoke(self, window, x, y):
        self.calls.append(("invoke", window, x, y))
        return {"done": "invoke"}

    def set_text(self, window, x, y, text):
        self.calls.append(("set_text", window, x, y, text))
        return {"done": "set_text"}

    def type_text(self, window, text):
        self.calls.append(("type", window, text))
        return {"characters": len(text)}

    def press_key(self, window, key):
        self.calls.append(("key", window, key))
        if key == "alt+f4":                              # the program exits
            self.listed = [entry for entry in self.listed if entry["pid"] != 1]
            self.running = False
        return {"key": key}

    def controls(self, window=None, max_depth=8, max_nodes=400):
        self._entry(window)
        return [{"role": "button", "name": f"in {window}", "value": None, "rect": [2, 2, 10, 6], "center": [7, 5]}]

    def processes(self):
        return [{"pid": 1, "running": self.running, "exit_code": None if self.running else 0}]

    def close(self):
        self.closed = True
        return {"closed": True}


def _main():
    return _window(7, "Editor", (100, 100, 64, 48), _RED)


def _dialog(rect=(110, 105, 20, 10)):
    return _window(8, "Save as", rect, _BLUE)


def _stranger():
    return _window(9, "Someone else's", (100, 100, 64, 48), _GREEN, pid=2)


def _tools(program):
    view = ProgramView(program, "Editor")
    assert view.find_main()["window"] == 7
    return view, BackgroundTools(view)


# --- one picture of the program's windows ---------------------------------------

def test_the_programs_windows_are_one_picture_and_another_process_window_is_never_in_it():
    program = _Program(_stranger(), _dialog(), _main())
    view, _tools_ = _tools(program)
    picture = view.picture(shown=True)
    assert picture.image.size == (64, 48)
    assert picture.image.getpixel((15, 8)) == _BLUE          # the dialog, where it lies over the main window
    assert picture.image.getpixel((1, 1)) == _RED            # never the other process's window in front
    assert picture.windows == (7, 8)


def test_a_point_goes_to_the_window_shown_there_and_keys_to_the_open_dialog():
    program = _Program(_stranger(), _dialog(), _main())
    view, tools = _tools(program)
    view.picture(shown=True)
    clicked = tools("AC_background_desktop_click", {"x": 12, "y": 7})
    tools("AC_background_desktop_click", {"x": 1, "y": 1})
    tools("AC_background_desktop_invoke", {"x": 29, "y": 14})
    tools("AC_background_desktop_type", {"text": "name"})
    tools("AC_background_desktop_key", {"key": "enter"})
    assert program.calls == [("click", 8, 2, 2), ("click", 7, 1, 1), ("invoke", 8, 19, 9), ("type", 8, "name"),
                             ("key", 8, "enter")]
    assert clicked["shown_in"] == 8
    program.close_window(8)
    tools("AC_background_desktop_type", {"text": "x"})
    assert program.calls[-1] == ("type", 7, "x")


def test_the_controls_are_listed_front_window_first_in_the_pictures_pixels():
    program = _Program(_dialog(), _main())
    view, tools = _tools(program)
    view.picture(shown=True)
    controls = tools("AC_background_desktop_controls", {})["controls"]
    assert [(control["window"], control["center"]) for control in controls] == [(8, [17, 10]), (7, [7, 5])]
    windows = tools("AC_background_desktop_windows", {})
    assert [window["in_picture"] for window in windows["windows"]] == [[10, 5, 20, 10], [0, 0, 64, 48]]


def test_a_dialog_past_the_main_windows_edge_grows_the_frame_and_points_follow_it():
    program = _Program(_dialog((150, 90, 30, 20)), _main())
    view, tools = _tools(program)
    picture = view.picture(shown=True)
    assert picture.image.size == (80, 58)
    assert picture.image.getpixel((0, 10)) == _RED
    assert picture.image.getpixel((55, 5)) == _BLUE
    tools("AC_background_desktop_click", {"x": 55, "y": 5})
    assert program.calls[-1] == ("click", 8, 5, 5)


def test_input_and_reads_are_refused_outside_the_program():
    program = _Program(_stranger(), _main())
    view, tools = _tools(program)
    view.picture(shown=True)
    with pytest.raises(BackgroundDesktopError, match="not a window of the program"):
        tools("AC_background_desktop_capture", {"window": 9})
    with pytest.raises(BackgroundDesktopError, match="not a window of the program"):
        tools("AC_background_desktop_key", {"key": "a", "window": "Someone"})
    assert program.calls == []


def test_the_main_window_closing_is_followed_and_a_closed_program_says_so():
    program = _Program(_dialog(), _main())
    view, tools = _tools(program)
    view.picture(shown=True)
    program.close_window(7)
    assert view.picture().image.getpixel((0, 0)) == _BLUE      # the dialog is followed
    assert [entry["window"] for entry in view.followed] == [7, 8]
    program.close_window(8)
    closed = view.picture(shown=True)
    assert closed.closed
    assert not closed.blank
    assert closed.image.getpixel((0, 0)) == CLOSED_PAPER
    with pytest.raises(BackgroundDesktopError, match="windows are closed"):
        tools("AC_background_desktop_click", {"x": 1, "y": 1})


def test_a_desktop_lists_only_the_windows_of_its_own_job():
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    desktop = object.__new__(BackgroundDesktop)
    desktop._parker = None
    desktop.windows = lambda: [{"window": 1, "pid": 10}, {"window": 2, "pid": 20}]
    desktop._in_job = lambda pid: pid == 10
    assert desktop.program_windows() == [{"window": 1, "pid": 10}]


def test_a_film_frame_of_another_size_keeps_its_shape():
    import numpy as np
    frame = np.full((40, 80, 3), 255, dtype=np.uint8)
    fitted = _fitted(frame, (40, 40))
    assert fitted.shape == (40, 40, 3)
    assert fitted[0, 20].tolist() == [0, 0, 0]
    assert fitted[20, 20].tolist() == [255, 255, 255]


# --- whole runs ------------------------------------------------------------------------

def _spec(decisions, **overrides):
    spec = {"name": "editor", "launch": {"argv": ["editor.exe"]}, "window": "Editor",
            "agent": {"goal": "close the editor", "backend": "scripted", "decisions": decisions},
            "record": {"fps": 20, "settle_seconds": 0, "min_frames": 1}}
    spec.update(overrides)
    return spec


def _run(tmp_path, spec, program, **options):
    return run_background_regression(spec, str(tmp_path / "run"), desktop_factory=lambda _spec: program, **options)


def _check(report, name):
    return next(entry for entry in report["checks"] if entry["name"] == name)


_CLOSING = [{"tool": "AC_background_desktop_type", "input": {"text": "x"}},
            {"tool": "AC_background_desktop_key", "input": {"key": "alt+f4"}},
            {"tool": "AC_background_desktop_click", "input": {"x": 1, "y": 1}},
            {"stop": True, "message": "the editor has closed"}]


def test_a_program_that_closes_keeps_every_step_and_passes_its_exit_check(tmp_path):
    program = _Program(_main())
    report = _run(tmp_path, _spec(_CLOSING, checks={"program_exits": True}), program)
    assert report["passed"], report["checks"]
    assert report["steps"] == 3
    assert "windows are closed" in _check(report, "drive")["detail"]          # the click after it, an error
    assert "the program exited" in _check(report, "program_exits")["detail"]
    with Image.open(tmp_path / "run" / "final.png") as final:
        assert final.getpixel((0, 0)) == CLOSED_PAPER


def test_a_program_that_must_still_run_fails_when_it_closed(tmp_path, monkeypatch):
    from je_auto_control.utils.background_regression import runner
    monkeypatch.setattr(runner, "_EXIT_GRACE_SECONDS", 0.3)
    report = _run(tmp_path, _spec(_CLOSING, checks={"program_exits": False}), _Program(_main()))
    assert not _check(report, "program_exits")["passed"]
    report = _run(tmp_path, _spec(_CLOSING[:1] + _CLOSING[3:], checks={"program_exits": True}),
                  _Program(_main()))
    assert not _check(report, "program_exits")["passed"]
    assert "still runs" in _check(report, "program_exits")["detail"]


class _SaysHowItIs(_Program):
    """The same program, publishing its state."""

    fields = {"saved": True, "count": 1}

    def state(self, expect=None, timeout=10.0, poll=0.1, program=None):
        self.calls.append(("state", expect, timeout))
        if not holds(self.fields, expect):
            raise BackgroundDesktopTimeout(f"the program's state did not become {expect}")
        return SimpleNamespace(revision=4)


def test_a_run_is_held_to_the_state_its_program_publishes(tmp_path):
    program = _SaysHowItIs(_main())
    report = _run(tmp_path, _spec(_CLOSING[:1] + _CLOSING[3:], checks={"state": {"saved": True}}), program)
    assert report["passed"], report["checks"]
    assert "revision 4" in _check(report, "state")["detail"]
    report = _run(tmp_path, _spec(_CLOSING[:1] + _CLOSING[3:], checks={"state": {"count": True}}), program)
    assert not report["passed"]
    assert "did not become" in _check(report, "state")["detail"]                # 1 is not true


@pytest.mark.parametrize("value", [{}, [], "saved", {"saved": 0.5}, {"a b": 1}])
def test_a_state_that_no_program_could_publish_is_refused_when_the_spec_is_read(value):
    with pytest.raises(BackgroundRegressionError, match="checks.state"):
        load_spec(_spec(_CLOSING, checks={"state": value}))


@pytest.mark.parametrize("value", ["yes", 1])
def test_program_exits_is_true_or_false(value):
    with pytest.raises(BackgroundRegressionError, match="program_exits"):
        load_spec(_spec(_CLOSING, checks={"program_exits": value}))


# --- the model's own verdict -------------------------------------------------------------

def _model_spec():
    return _spec([], agent={"goal": "type x", "backend": "anthropic"})


@pytest.mark.parametrize("stop, passed, said", [
    ({"stop": True, "success": True, "message": "x is shown"}, True, "x is shown"),
    ({"stop": True, "success": False, "message": "no field"}, False, "says the goal was not met"),
    ({"stop": True, "message": "x is shown"}, False, "without saying whether the goal was met"),
])
def test_a_models_run_passes_only_when_it_says_the_goal_was_met(tmp_path, stop, passed, said):
    backend = FakeAgentBackend([{"tool": "AC_background_desktop_type", "input": {"text": "x"}}, stop])
    report = _run(tmp_path, _model_spec(), _Program(_main()), backend=backend)
    assert _check(report, "drive")["passed"] is passed
    assert said in _check(report, "drive")["detail"]
    trajectory = (tmp_path / "run" / "trajectory.jsonl").read_text(encoding="utf-8").splitlines()
    assert ('"success"' in trajectory[-1]) is ("success" in stop)


def test_scripted_decisions_without_success_still_pass(tmp_path):
    report = _run(tmp_path, _spec(_CLOSING[:1] + _CLOSING[3:]), _Program(_main()))
    assert _check(report, "drive")["passed"]


# --- live ------------------------------------------------------------------------

#: A Win32 program (Tk reads the mouse buttons' state, which posted clicks leave as it was): a dark grey main
#: window with a label and, over it, an owned dialog whose OK button fills it and writes the marker file when pressed.
_WIN32_DIALOG = '''
import ctypes, sys
from ctypes import wintypes
user32, gdi32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("kernel32")
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                   wintypes.HINSTANCE, wintypes.LPVOID]
gdi32.GetStockObject.restype = wintypes.HBRUSH
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR)]
made = {}
def proc(hwnd, message, wparam, lparam):
    if message == 0x0111 and lparam == made.get("button"):          # WM_COMMAND from the OK button
        open(sys.argv[1], "w").write("pressed"); user32.DestroyWindow(made["box"]); return 0
    if message == 0x0113:                                            # WM_TIMER: give up after a minute
        user32.DestroyWindow(made["main"]); return 0
    if message == 0x0002 and hwnd == made.get("main"):               # WM_DESTROY of the main window
        user32.PostQuitMessage(0); return 0
    return user32.DefWindowProcW(hwnd, message, wparam, lparam)
callback = WNDPROC(proc)
instance = kernel32.GetModuleHandleW(None)
user32.RegisterClassW(ctypes.byref(WNDCLASSW(0, callback, 0, 0, instance, None, None, gdi32.GetStockObject(3), None,
                                             "acRegressionDialog")))
made["main"] = user32.CreateWindowExW(0, "acRegressionDialog", "ac-dialog-target", 0x10CF0000, 40, 40, 420, 300,
                                      None, None, instance, None)
user32.CreateWindowExW(0, "STATIC", "main window", 0x50000000, 8, 8, 160, 24, made["main"], None, instance, None)
made["box"] = user32.CreateWindowExW(0, "acRegressionDialog", "ac-dialog-box", 0x90C00000, 120, 120, 220, 140,
                                     made["main"], None, instance, None)
area = wintypes.RECT(); user32.GetClientRect(made["box"], ctypes.byref(area))
made["button"] = user32.CreateWindowExW(0, "BUTTON", "OK", 0x50000000, 0, 0, area.right, area.bottom, made["box"],
                                        None, instance, None)
user32.SetTimer(made["main"], 1, 60000, None)
message = wintypes.MSG()
while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
    user32.TranslateMessage(ctypes.byref(message)); user32.DispatchMessageW(ctypes.byref(message))
'''

_TK_EXIT = '''
import tkinter as tk
root = tk.Tk(); root.title("ac-exit-target"); root.geometry("320x120+40+40")
tk.Label(root, text="press Escape to quit", font=("Segoe UI", 14)).pack()
root.bind("<Escape>", lambda _event: root.destroy())
root.after(60000, root.destroy); root.mainloop()
'''


def _live_script(tmp_path, source):
    if sys.platform != "win32":
        pytest.skip("the live run uses a hidden Windows desktop")
    script = tmp_path / "target.py"
    script.write_text(source, encoding="utf-8")
    return script


def _live_tk(tmp_path, source):
    if sys.platform != "win32":
        pytest.skip("the live run uses a hidden Windows desktop")
    pytest.importorskip("tkinter")
    if subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                      capture_output=True, timeout=30).returncode != 0:
        pytest.skip("this interpreter's Tk does not start")
    script = tmp_path / "target.py"
    script.write_text(source, encoding="utf-8")
    return script


class _PressesTheDialogsButton(AgentBackend):
    """Lists the program's windows, clicks the middle of the dialog where the run's picture shows it, then stops.

    It notes whether the dialog's light button showed there (the main window is dark) before and after.
    """

    def __init__(self) -> None:
        self.point = None
        self.light = []

    def _light_at(self, screenshot):
        import io
        with Image.open(io.BytesIO(screenshot)) as picture:
            return min(picture.convert("RGB").getpixel(self.point)) > 100

    def decide_next_action(self, goal, screenshot, history):
        if not history:
            return {"tool": "AC_background_desktop_windows", "input": {}}
        if self.point is None:
            box = next(window for window in history[-1].result["windows"] if window["title"] == "ac-dialog-box")
            left, top, width, height = box["in_picture"]
            self.point = (left + width // 2, top + height // 2)
            self.light.append(self._light_at(screenshot))
            return {"tool": "AC_background_desktop_click", "input": {"x": self.point[0], "y": self.point[1]}}
        self.light.append(self._light_at(screenshot))
        return {"stop": True, "success": not history[-1].error, "message": "pressed"}


def test_a_live_dialog_is_in_the_runs_picture_and_a_click_on_its_button_reaches_it(tmp_path):
    script = _live_script(tmp_path, _WIN32_DIALOG)
    marker = tmp_path / "pressed.txt"
    spec = {"name": "win32 dialog", "launch": {"argv": [sys.executable, str(script), str(marker)]},
            "window": "ac-dialog-target", "agent": {"goal": "press OK", "backend": "scripted",
                                                    "decisions": [{"stop": True}]},
            "record": {"fps": 4, "settle_seconds": 0.5}}
    backend = _PressesTheDialogsButton()
    report = run_background_regression(spec, str(tmp_path / "run"), backend=backend)
    assert report["passed"], report["checks"]
    assert backend.light == [True, False]               # the dialog was in the picture, then it was gone
    assert marker.read_text(encoding="utf-8") == "pressed"
    clicked = [entry for entry in report["checks"] if entry["name"] == "drive"]
    assert clicked[0]["passed"]


def test_a_live_program_that_exits_on_a_key_keeps_its_steps_and_passes_its_exit_check(tmp_path):
    script = _live_tk(tmp_path, _TK_EXIT)
    spec = {"name": "tk exit", "launch": {"argv": [sys.executable, str(script)]}, "window": "ac-exit-target",
            "agent": {"goal": "quit the program", "backend": "scripted", "decisions": [
                {"tool": "AC_background_desktop_key", "input": {"key": "escape"}},
                {"tool": "AC_background_desktop_capture", "input": {}},
                {"stop": True, "success": True, "message": "the program has closed"}]},
            "record": {"fps": 4, "settle_seconds": 1.0},
            "checks": {"program_exits": True}}
    report = run_background_regression(spec, str(tmp_path / "run"))
    assert report["passed"], report["checks"]
    assert report["steps"] == 2
    steps = (tmp_path / "run" / "trajectory.jsonl").read_text(encoding="utf-8").splitlines()
    assert '"closed": true' in steps[1]
    assert (tmp_path / "run" / "final.png").is_file()
