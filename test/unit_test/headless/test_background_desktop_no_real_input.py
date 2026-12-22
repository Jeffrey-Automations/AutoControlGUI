"""What runs on a hidden desktop never sends real input, moves the cursor or takes the foreground.

Windows does not say who sent an input event, so "the user moved the mouse, not us" can only be true if the
code has no way to do it: the package's source is read for every call that could, and a real hidden session is
driven with those calls set to fail the test.
"""
import ast
import importlib.util
import pathlib
import subprocess  # nosec B404  # reason: the live test starts this interpreter on a literal script
import sys

import pytest

import je_auto_control

_WINDOWS = sys.platform == "win32"
_PACKAGE = pathlib.Path(je_auto_control.__file__).parent / "utils"
#: Win32 calls that reach the desktop the user is looking at, whoever makes them.
_REAL = frozenset({"SendInput", "SetCursorPos", "mouse_event", "keybd_event", "SetForegroundWindow", "SwitchDesktop",
                   "SetActiveWindow", "BlockInput", "ClipCursor", "SetPhysicalCursorPos", "BringWindowToTop",
                   "SwitchToThisWindow", "AllowSetForegroundWindow"})
#: The only places that make one, both of the off-screen mode: waking the display when asked, and handing
#: the foreground back to the window the user had.
_ALLOWED = {("_screen.py", "wake_display", "SendInput"), ("_offscreen.py", "_give_back", "SetForegroundWindow"),
            ("_offscreen.py", "_give_back", "BringWindowToTop")}
#: Modules of the library that send real input; nothing that serves a session may import one.
_INPUT_MODULES = ("auto_control_mouse", "auto_control_keyboard", "win32_ctype_mouse_control",
                  "win32_ctype_keyboard_control", "win32_ctype_input")


def _calls(folder):
    """(file, innermost function, name) of every call of an attribute named in ``_REAL``."""
    for path in sorted((_PACKAGE / folder).glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in (node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)):
            for node in ast.walk(function):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _REAL:
                    yield path.name, function.name, node.func.attr


def _imports(folder):
    for path in sorted((_PACKAGE / folder).glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                yield path.name, [node.module or "", *(name.name for name in node.names)]
            elif isinstance(node, ast.Import):
                yield path.name, [name.name for name in node.names]


@pytest.mark.parametrize("folder", ["background_desktop", "background_regression"])
def test_only_the_off_screen_mode_has_a_call_that_reaches_the_users_desktop(folder):
    assert set(_calls(folder)) <= _ALLOWED


@pytest.mark.parametrize("folder", ["background_desktop", "background_regression"])
def test_no_module_imports_the_librarys_real_input(folder):
    named = [(name, module) for name, modules in _imports(folder) for module in modules
             if any(module.endswith(real) for real in _INPUT_MODULES)]
    assert named == []


def test_the_frame_hook_a_program_is_given_has_no_such_call_either():
    sources = "".join(path.read_text(encoding="utf-8", errors="replace")
                      for path in (_PACKAGE / "background_desktop/native").glob("*.c"))
    assert sources
    assert [name for name in _REAL if f"{name}(" in sources] == []


_TARGET = '''
import sys, tkinter as tk
root = tk.Tk(); root.title("ac-no-real-input"); entry = tk.Entry(root); entry.pack(); entry.focus_set()
tk.Button(root, text="Go").pack()
root.after(20000, root.destroy); root.mainloop()
'''


@pytest.mark.skipif(not _WINDOWS, reason="hidden desktops are a Windows feature")
def test_a_hidden_session_does_everything_without_one(tmp_path, monkeypatch):
    if subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                      capture_output=True, timeout=30).returncode != 0:
        pytest.skip("this interpreter's Tk does not start")
    from je_auto_control.utils.background_desktop import _screen, _win32, desktop
    from je_auto_control.utils.process_memory.noninterference import DesktopNoninterferenceMonitor, DesktopSample
    reached = []

    def refuse(name):
        return lambda *_args: reached.append(name) or 0

    for name in _REAL:
        monkeypatch.setattr(_win32.api().user32, name, refuse(name), raising=False)
    monkeypatch.setattr(_screen, "wake_display", refuse("wake_display"))
    script = tmp_path / "target.py"
    script.write_text(_TARGET, encoding="utf-8")
    front = DesktopSample(1, 4, 0, 0, 0)
    readings = {"now": front}
    monitor = DesktopNoninterferenceMonitor(probe=lambda: readings["now"])
    with desktop.BackgroundDesktop(wake_display=True) as hidden:
        with hidden.watch_noninterference(monitor) as watch:
            hidden.launch([sys.executable, str(script)])
            window = hidden.wait_window("ac-no-real-input", timeout=20)["window"]
            handle = window["window"]
            hidden.capture(handle)
            hidden.click(handle, window["rect"][2] // 2, window["rect"][3] - 12)
            hidden.click(handle, 20, window["rect"][3] - 12, "right", True)
            hidden.type_text(handle, "text")
            hidden.press_key(handle, "ctrl+a")
            hidden.press_key(handle, "tab")
            if importlib.util.find_spec("comtypes") is not None:
                hidden.controls(handle)
            readings["now"] = DesktopSample(2, 4, 50, 60, 70)         # the user works meanwhile
        assert watch.evidence.status == "user_active"
        with hidden.watch_noninterference(monitor) as watch:         # were its window ever in front, it would tell
            readings["now"] = DesktopSample(handle, window["pid"], 50, 60, 70)
        assert watch.evidence.status == "disturbed"
        assert watch.evidence.detail == "owned_process_in_foreground"
    assert reached == []
