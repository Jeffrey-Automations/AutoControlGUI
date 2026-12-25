"""A program on a background desktop pastes and copies, and the user keeps the clipboard they had.

Windows has one clipboard per window station. The tests that need a real one therefore run in a child
process with a window station of its own, where an edit control stands for the program and plain clipboard
calls for the user: whoever runs the suite keeps what they copied. One test goes the whole way, with a
program on a real hidden desktop and the machine's own clipboard, where that is asked for (CI does).
"""
import json
import os
import shutil
import subprocess  # nosec B404  # reason: the live tests start this interpreter on a literal script
import sys
import textwrap
import time

import pytest

_WINDOWS = sys.platform == "win32"
_REAL_CLIPBOARD = "JE_AUTOCONTROL_TEST_REAL_CLIPBOARD"
windows_only = pytest.mark.skipif(not _WINDOWS, reason="Windows shares one clipboard between desktops")

#: The child's stage: a window station of its own, an edit control as the program, the user's clipboard calls.
_STAGE = r'''
import ctypes, json, os, sys, threading, time
from ctypes import wintypes as w
user32 = ctypes.WinDLL("user32", use_last_error=True)
for name, result, arguments in [
        ("CreateWindowStationW", w.HANDLE, [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID]),
        ("SetProcessWindowStation", w.BOOL, [w.HANDLE]),
        ("CreateDesktopW", w.HANDLE, [w.LPCWSTR, w.LPVOID, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID]),
        ("SetThreadDesktop", w.BOOL, [w.HANDLE]),
        ("CreateWindowExW", w.HWND, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, w.HWND, w.HANDLE, w.HINSTANCE, w.LPVOID]),
        ("SendMessageW", ctypes.c_ssize_t, [w.HWND, w.UINT, w.WPARAM, w.LPARAM])]:
    getattr(user32, name).restype, getattr(user32, name).argtypes = result, arguments
station = user32.CreateWindowStationW(None, 0, 0x37F, None)
if not station or not user32.SetProcessWindowStation(station):
    print(json.dumps({"skip": f"no window station of its own: {ctypes.get_last_error()}"}))
    sys.exit(0)
places = [user32.CreateDesktopW(name, None, None, 0, 0x10000000, None) for name in ("user", "program")]
user32.SetThreadDesktop(places[1])
edit = user32.CreateWindowExW(0, "EDIT", None, 0x80000084 | 0x40, 0, 0, 400, 200, None, None, None, None)

from je_auto_control.utils.background_desktop import _clipboard, _clipboard_turn
from je_auto_control.utils.background_desktop.errors import (
    BackgroundDesktopClipboard, BackgroundDesktopError, BackgroundDesktopTimeout)
api = _clipboard.ClipboardApi()
turns = _clipboard_turn.ClipboardTurns(lambda pid: pid == os.getpid())
HTML = user32.RegisterClipboardFormatW("HTML Format")

def user_copies(*formats):
    with _clipboard.opened(api):
        user32.EmptyClipboard()
        for number, data in formats:
            api.write(number, data)

def on_clipboard():
    with _clipboard.opened(api):
        return {api.name(number): data.hex() for number, data in _clipboard.take_off(api).formats
                if "Clipboard" not in api.name(number) and number != 16}     # 16: the locale, Windows' own

def text_of(window):
    held = ctypes.create_unicode_buffer(4000)
    user32.SendMessageW(window, 0x000D, 4000, ctypes.addressof(held))
    return held.value

def set_text(window, text):
    held = ctypes.create_unicode_buffer(text)
    user32.SendMessageW(window, 0x000C, 0, ctypes.addressof(held))

def tell(message):
    return lambda: user32.SendMessageW(edit, message, 0, 0)

PASTE, COPY, SELECT = 0x0302, 0x0301, 0x00B1
def wide(text):
    return (text + "\0").encode("utf-16-le")
mine = [(13, wide("the user's")), (HTML, b"<b>the user's</b>\0"), (8, bytes(40))]
'''


def _on_stage(tmp_path, scene):
    """Run ``scene`` in a child with a clipboard of its own; what it left in ``out``."""
    script = tmp_path / "scene.py"
    script.write_text(_STAGE + "\nout = {}\n" + textwrap.dedent(scene) + "\nprint(json.dumps(out))\n",
                      encoding="utf-8")
    environment = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "PYTHONUTF8": "1",
                   "PYTHONPATH": os.pathsep.join(path for path in sys.path if path)}
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, encoding="utf-8",  # nosec B603  # reason: this interpreter on a script written above
                          timeout=90, check=False, env=environment, cwd=tmp_path)
    assert done.returncode == 0, done.stderr[-3000:]
    result = json.loads(done.stdout.strip().splitlines()[-1])
    if "skip" in result:
        pytest.skip(result["skip"])
    return result


@windows_only
def test_a_program_pastes_and_the_user_has_everything_back(tmp_path):
    out = _on_stage(tmp_path, r'''
        user_copies(*mine)
        out["before"] = on_clipboard()
        out["done"] = turns.paste("one\ntwo", tell(PASTE), lambda: None)
        out["after"] = on_clipboard()
        out["program"] = text_of(edit)
    ''')
    assert out["program"] == "one\r\ntwo"
    assert out["done"]["read_by"] == "program"
    assert out["done"]["clipboard"] == "restored"
    assert out["done"]["pasted"] == 7
    assert out["before"] == out["after"]
    assert set(out["after"]) >= {"format 13", "HTML Format", "format 8"}    # and those Windows adds itself


@windows_only
def test_two_sessions_and_the_user_never_get_each_others_text(tmp_path):
    out = _on_stage(tmp_path, r'''
        user_copies(*mine)
        out["before"] = on_clipboard()
        errors, texts = [], {}
        def session(number):
            try:
                user32.SetThreadDesktop(places[1])
                window = user32.CreateWindowExW(0, "EDIT", None, 0x80000080, 0, 0, 400, 40, None, None, None, None)
                own = _clipboard_turn.ClipboardTurns(lambda pid: pid == os.getpid())
                for turn in range(4):
                    set_text(window, "")
                    own.paste(f"session {number} turn {turn}", lambda: user32.SendMessageW(window, PASTE, 0, 0),
                              lambda: None)
                    texts[f"{number}.{turn}"] = text_of(window)
            except Exception as error:  # reason: reported to the test
                errors.append(repr(error))
        threads = [threading.Thread(target=session, args=(number,)) for number in range(2)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        out.update(errors=errors, texts=texts, after=on_clipboard())
    ''')
    assert out["errors"] == []
    assert out["texts"] == {f"{number}.{turn}": f"session {number} turn {turn}"
                            for number in range(2) for turn in range(4)}
    assert out["before"] == out["after"]


@windows_only
def test_a_program_that_reads_nothing_is_an_error_and_the_user_has_everything_back(tmp_path):
    out = _on_stage(tmp_path, r'''
        user_copies(*mine)
        out["before"] = on_clipboard()
        try:
            turns.paste("never read", lambda: None, lambda: None, timeout=0.3)
        except BackgroundDesktopTimeout as error:
            out["error"] = str(error)
        out["after"] = on_clipboard()
    ''')
    assert "read nothing from the clipboard within 0.3 s" in out["error"]
    assert out["before"] == out["after"]


@windows_only
def test_what_the_user_copies_during_a_turn_is_what_they_have_after_it(tmp_path):
    out = _on_stage(tmp_path, r'''
        user_copies(*mine)
        def paste_then_user_copies():
            tell(PASTE)()
            user_copies((13, wide("newer")))
        out["paste"] = turns.paste("for the program", paste_then_user_copies, lambda: None)
        out["program"] = text_of(edit)
        out["after_paste"] = on_clipboard()
    ''')
    assert out["program"] == "for the program"
    assert out["paste"]["clipboard"] == "newer copy kept"
    assert out["after_paste"] == {"format 13": "newer\0".encode("utf-16-le").hex()}


@windows_only
@pytest.mark.parametrize("put_there, reason", [
    ("[(0x0201, b'handle')]", "format 513"),
    ("[(user32.RegisterClipboardFormatW('FileContents'), b'part')]", "FileContents"),
    ("[(13, wide('x' * 300))]", "too much to put back"),
])
def test_a_clipboard_that_could_not_be_put_back_is_left_alone(tmp_path, put_there, reason):
    out = _on_stage(tmp_path, f'''
        _clipboard.MAX_SAVED_BYTES = 500
        user_copies(*{put_there})
        before = api.sequence()
        for name, turn in (("paste", lambda: turns.paste("text", tell(PASTE), lambda: None)),
                           ("copy", lambda: turns.copy(tell(COPY), lambda: None))):
            try:
                turn()
            except BackgroundDesktopClipboard as error:
                out[name] = str(error)
        out["untouched"] = api.sequence() == before
        out["program"] = text_of(edit)
    ''')
    assert reason in out["paste"]
    assert reason in out["copy"]
    assert out["untouched"] is True
    assert out["program"] == ""


@windows_only
def test_a_programs_copy_is_returned_and_the_user_has_everything_back(tmp_path):
    out = _on_stage(tmp_path, r'''
        user_copies(*mine)
        out["before"] = on_clipboard()
        set_text(edit, "the program's words")
        user32.SendMessageW(edit, SELECT, 4, 11)
        out["copied"] = turns.copy(tell(COPY), lambda: None)
        out["after"] = on_clipboard()
        user32.SendMessageW(edit, SELECT, 0, 0)
        before = api.sequence()
        try:
            turns.copy(tell(COPY), lambda: None, timeout=0.3)
        except BackgroundDesktopTimeout as error:
            out["nothing"] = str(error)
        out["untouched"] = api.sequence() == before
    ''')
    assert out["copied"]["text"] == "program"
    assert out["copied"]["clipboard"] == "restored"
    assert out["before"] == out["after"]
    assert "copied nothing within 0.3 s" in out["nothing"]
    assert out["untouched"] is True


@windows_only
def test_an_empty_clipboard_is_empty_again_and_a_copy_without_text_is_an_error(tmp_path):
    out = _on_stage(tmp_path, r'''
        user_copies()
        turns.paste("text", tell(PASTE), lambda: None)
        with _clipboard.opened(api):
            out["left"] = [api.name(number) for number in api.offered()]
        user_copies((13, wide("the user's")))
        try:
            turns.copy(lambda: user_copies((HTML, b"<b>only</b>")), lambda: None)
        except BackgroundDesktopError as error:
            out["error"] = str(error)
        out["after"] = on_clipboard()
        try:
            turns.paste("a\0b", tell(PASTE), lambda: None)
        except BackgroundDesktopError as error:
            out["null"] = str(error)
    ''')
    assert out["left"] == []
    assert "copied no text, only HTML Format" in out["error"]
    assert out["after"] == {"format 13": "the user's\0".encode("utf-16-le").hex()}
    assert "null character" in out["null"]


@windows_only
def test_a_format_nobody_could_have_pasted_is_named_and_the_rest_comes_back(tmp_path):
    out = _on_stage(tmp_path, r'''
        with _clipboard.opened(api):
            user32.EmptyClipboard()
            api.write(13, wide("the user's"))
            user32.SetClipboardData(user32.RegisterClipboardFormatW("Broken Promise"), None)
        out["done"] = turns.paste("text", tell(PASTE), lambda: None)
        out["after"] = on_clipboard()
    ''')
    assert out["done"]["not_restored"] == ["Broken Promise"]
    assert out["after"] == {"format 13": "the user's\0".encode("utf-16-le").hex()}


_PROGRAM = r'''
import sys, tkinter
root = tkinter.Tk(); root.title("ac clipboard test"); root.geometry("300x80")
field = tkinter.Entry(root); field.pack(); field.focus_force()
def tell():
    with open(sys.argv[1], "w", encoding="utf-8") as out:
        out.write(field.get())
    root.after(50, tell)
tell(); root.mainloop()
'''


def _wait_until(holds, seconds=10.0):
    deadline = time.monotonic() + seconds
    while not holds() and time.monotonic() < deadline:
        time.sleep(0.05)
    return holds()


@windows_only
@pytest.mark.skipif(not (os.environ.get(_REAL_CLIPBOARD) or os.environ.get("GITHUB_ACTIONS")),
                    reason=f"uses the machine's own clipboard; set {_REAL_CLIPBOARD}=1 to run it")
def test_a_program_on_a_hidden_desktop_uses_the_machines_own_clipboard(tmp_path):
    from je_auto_control.utils.background_desktop import BackgroundDesktop, _clipboard
    api = _clipboard.ClipboardApi()

    def held():
        with _clipboard.opened(api):
            return _clipboard.take_off(api)

    program, told = tmp_path / "program.py", tmp_path / "told.txt"
    program.write_text(_PROGRAM, encoding="utf-8")
    before = held()
    with BackgroundDesktop() as desktop:
        desktop.launch([sys.executable, str(program), str(told)])
        window = desktop.wait_window("ac clipboard test", timeout=30)["window"]["window"]
        assert _wait_until(told.exists)
        pasted = desktop.paste_text(window, "typed by nobody")
        assert (pasted["read_by"], pasted["clipboard"]) == ("unknown", "restored"), "Tk opens it in nobody's name"
        assert _wait_until(lambda: told.read_text(encoding="utf-8") == "typed by nobody")
        desktop.press_key(window, "ctrl+a")
        desktop.press_key(window, "shift+home")
        copied = desktop.copy_text(window)
        assert copied["text"] == "typed by nobody", copied
        assert "clipboard_replaced" not in desktop.press_key(window, "end")
    names = {number: data for number, data in held().formats if data != bytes(4)}
    assert {number: names.get(number) for number, data in before.formats if data != bytes(4)} == {
        number: data for number, data in before.formats if data != bytes(4)}


@pytest.mark.skipif(sys.platform != "linux" or not shutil.which("Xvfb") or not shutil.which("xclip"),
                    reason="needs Linux with Xvfb and xclip")
def test_on_linux_a_program_uses_the_clipboard_of_its_own_display(tmp_path):
    pytest.importorskip("Xlib")
    pytest.importorskip("tkinter")
    from je_auto_control.utils.background_desktop import BackgroundDesktop, BackgroundDesktopTimeout
    from je_auto_control.utils.clipboard.clipboard import _linux_get
    program, told = tmp_path / "program.py", tmp_path / "told.txt"
    program.write_text(_PROGRAM, encoding="utf-8")
    with BackgroundDesktop() as desktop:
        desktop.launch([sys.executable, str(program), str(told)])
        window = desktop.wait_window("ac clipboard test", timeout=30)["window"]["window"]
        assert _wait_until(told.exists)
        assert desktop.paste_text(window, "typed by nobody")["clipboard"] == "the desktop's own"
        assert _wait_until(lambda: told.read_text(encoding="utf-8") == "typed by nobody")
        with pytest.raises(BackgroundDesktopTimeout, match="copied no text"):
            desktop.copy_text(window, "end", timeout=0.3)
        assert _linux_get(desktop._environment()) == "typed by nobody"  # pylint: disable=protected-access
        desktop.press_key(window, "shift+home")
        assert desktop.copy_text(window)["text"] == "typed by nobody"


@windows_only
def test_a_turn_waits_for_another_sessions_and_then_gives_up(tmp_path, monkeypatch):
    from je_auto_control.utils.background_desktop import _clipboard_turn
    from je_auto_control.utils.background_desktop.errors import BackgroundDesktopTimeout
    monkeypatch.setattr(_clipboard_turn, "_folder", lambda: tmp_path)
    with _clipboard_turn.machine_turn():
        with pytest.raises(BackgroundDesktopTimeout, match="has had the clipboard for 0.1 s"):
            with _clipboard_turn.machine_turn(wait_s=0.1):
                pass
    with _clipboard_turn.machine_turn(wait_s=0.1):
        pass


@windows_only
def test_a_result_says_when_the_program_itself_replaced_the_clipboard():
    from je_auto_control.utils.background_desktop._clipboard import ClipboardWatch

    class _Api:
        number, process = 5, 0

        def sequence(self):
            return self.number

        def owner(self):
            return 1, self.process

    watch = ClipboardWatch(lambda pid: pid == 42)
    watch._api, watch._seen = _Api(), 5  # pylint: disable=protected-access
    assert watch.note({"key": "ctrl+c"}) == {"key": "ctrl+c"}
    watch._api.number, watch._api.process = 6, 7  # pylint: disable=protected-access
    assert watch.note({}) == {}, "the user copied something"
    watch._api.number, watch._api.process = 7, 42  # pylint: disable=protected-access
    assert watch.note({"key": "ctrl+c"}) == {"key": "ctrl+c", "clipboard_replaced": True}
    assert watch.note({}) == {}, "said once"
