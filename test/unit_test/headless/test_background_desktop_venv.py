"""A virtual environment's Python starts off-screen as any other program does, never on the user's screen.

``Scripts\\python.exe`` of a virtual environment is a launcher that starts the base interpreter as a child and does
not pass on that the first window starts minimized. The live test makes a real virtual environment.
"""
import json
import subprocess  # nosec B404  # reason: the live test makes a virtual environment with this interpreter
import sys
import time

import pytest

from je_auto_control.utils.background_desktop import _venv

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a virtual environment has a launcher on Windows only")

_LAUNCHER = "__PYVENV_LAUNCHER__"


def _environment(tmp_path, config, *names):
    base, scripts = tmp_path / "base", tmp_path / "env" / "Scripts"
    base.mkdir()
    scripts.mkdir(parents=True)
    for name in ("python.exe", "pythonw.exe", "python3.14t.exe", "pythonw3.14t.exe"):
        (base / name).write_bytes(b"MZ")
    for name in names or ("python.exe",):
        (scripts / name).write_bytes(b"MZ")
    (tmp_path / "env" / "pyvenv.cfg").write_text(config.format(base=base), encoding="utf-8")
    return base, scripts


@pytest.mark.parametrize("config", ["home = {base}\n", "HOME={base}\nversion = 3.12.1\n",
                                    "home = {base}\nexecutable = {base}\\python.exe\n",
                                    "home = {base}\nimplementation = CPython\nbase-executable = {base}\\python.exe\n",
                                    "home = {base}\nexecutable = {base}\\gone.exe\n"])
@pytest.mark.parametrize("name, started", [("python.exe", "python.exe"), ("python3.exe", "python.exe"),
                                           ("pythonw.exe", "pythonw.exe")])
def test_the_base_interpreter_is_started_and_told_its_environment(tmp_path, config, name, started):
    base, scripts = _environment(tmp_path, config, name)
    argv, extra = _venv.direct([str(scripts / name), "-u", "app.py"], {"A": "1"}, True)
    assert argv == [str(base / started), "-u", "app.py"]
    assert extra == {"A": "1", _LAUNCHER: str(scripts / name)}


def test_a_free_threaded_environment_keeps_its_own_interpreter(tmp_path):
    config = "home = {base}\nexecutable = {base}\\python3.14t.exe\n"
    base, scripts = _environment(tmp_path, config, "python.exe", "pythonw.exe")
    assert _venv.direct([str(scripts / "python.exe")], {}, True)[0] == [str(base / "python3.14t.exe")]
    assert _venv.direct([str(scripts / "pythonw.exe")], {}, True)[0] == [str(base / "pythonw3.14t.exe")]


@pytest.mark.parametrize("config", ["", "home\n", "home = {base}\\nowhere\n", "home = {base}\nimplementation = PyPy\n"])
def test_what_cannot_be_told_is_started_as_it_was_asked_for(tmp_path, config):
    _base, scripts = _environment(tmp_path, config)
    argv = [str(scripts / "python.exe"), "app.py"]
    assert _venv.direct(argv, {}, True) == (argv, {})


def test_other_programs_and_the_hidden_mode_are_left_alone(tmp_path):
    base, scripts = _environment(tmp_path, "home = {base}\n", "python.exe", "tool.exe")
    for program, needed in ((str(base / "python.exe"), True), (str(scripts / "tool.exe"), True), ("python", True),
                            (str(tmp_path / "missing" / "python.exe"), True), (str(scripts / "python.exe"), False)):
        assert _venv.direct([program], {}, needed) == ([program], {})


_WINDOW = '''
import ctypes, json, os, subprocess, sys, time
from ctypes import wintypes
ask = "import os, sys; print(sys.prefix, os.environ.get('__PYVENV_LAUNCHER__'), sep='|')"
child = subprocess.run([sys.executable, "-c", ask], capture_output=True, text=True).stdout.strip()
with open(sys.argv[1], "w", encoding="utf-8") as log:
    json.dump({"prefix": sys.prefix, "executable": sys.executable, "pid": os.getpid(), "child": child,
               "left": os.environ.get("__PYVENV_LAUNCHER__")}, log)
user32 = ctypes.WinDLL("user32")
user32.CreateWindowExW(0, "STATIC", "ac-venv-test", 0x10CF0000, 40, 40, 400, 240, None, None, None, None)
message, end = wintypes.MSG(), time.monotonic() + 60
time.sleep(0.3)                                     # a program still busy starting: it moves no window meanwhile
while time.monotonic() < end:
    while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
        user32.DispatchMessageW(ctypes.byref(message))
    time.sleep(0.005)
'''


def test_a_program_of_a_virtual_environment_never_shows_on_the_screen(tmp_path):
    from je_auto_control.utils.background_desktop import _offscreen, desktop
    root, script, log = tmp_path / "env", tmp_path / "target.py", tmp_path / "log.json"
    script.write_text(_WINDOW, encoding="utf-8")
    base = getattr(sys, "_base_executable", sys.executable)
    subprocess.run([base, "-m", "venv", "--without-pip", str(root)],  # nosec B603  # reason: this interpreter's own venv
                   check=True, timeout=120)
    program = root / "Scripts" / "python.exe"
    places = []
    with desktop.BackgroundDesktop(mode="offscreen") as session:
        pid = session.launch([str(program), str(script), str(log)])["pid"]
        end = time.monotonic() + 60
        while time.monotonic() < end:
            found = [entry["rect"][0] for entry in session.windows() if entry["title"] == "ac-venv-test"]
            if found and not places:
                end = time.monotonic() + 0.7
            places += found
        parked = session._thread.call(_offscreen.park_point).x  # pylint: disable=protected-access
    assert places
    assert min(places) >= parked
    said = json.loads(log.read_text(encoding="utf-8"))
    assert said["pid"] == pid
    assert said["prefix"].lower() == str(root).lower()                  # it runs in its environment
    assert said["executable"].lower() == str(program).lower()
    assert said["child"].lower().startswith(str(root).lower())          # and so does what it starts
