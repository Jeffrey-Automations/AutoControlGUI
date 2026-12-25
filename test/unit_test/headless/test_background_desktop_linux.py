"""Linux background desktops: an Xvfb display of the session's own, driven through XTEST and AT-SPI.

The live tests run where Linux has Xvfb and python-Xlib (CI's Linux job, the X11 image). Their target
is a small python-Xlib program that logs every key and click it is sent and paints itself a known
colour, so what arrived and what is seen are read back from the program itself.
"""
import os
import shutil
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from je_auto_control.utils.background_desktop import _xcookie
from je_auto_control.utils.background_desktop._x11_names import char_keysym, role_name, xauthority_entries

_LIVE = sys.platform == "linux" and shutil.which("Xvfb") is not None


def test_roles_and_characters_are_spelled_for_x():
    assert role_name("push button") == "button"
    assert role_name("entry") == "edit"
    assert role_name("tree table") == "tree_table"
    assert char_keysym("a") == ord("a")
    assert char_keysym("é") == 0xE9
    assert char_keysym("\n") == 0xFF0D
    assert char_keysym("字") == 0x01000000 | ord("字")


def test_the_cookie_file_names_the_display_for_this_host_and_any_host():
    data = xauthority_entries(7, b"\x01" * 16)
    entries, offset = [], 0
    while offset < len(data):
        family = struct.unpack_from(">H", data, offset)[0]
        offset += 2
        fields = []
        for _ in range(4):
            length = struct.unpack_from(">H", data, offset)[0]
            fields.append(data[offset + 2:offset + 2 + length])
            offset += 2 + length
        entries.append((family, *fields))
    assert [entry[0] for entry in entries] == [256, 65535]
    assert all(entry[2] == b"7" and entry[3] == b"MIT-MAGIC-COOKIE-1" and entry[4] == b"\x01" * 16
               for entry in entries)


def test_only_a_display_being_opened_here_gets_a_cookie_of_ours(monkeypatch):
    monkeypatch.setitem(_xcookie._cookies, 7, b"ours")
    look_up = _xcookie.own_cookies_first(lambda _sock, _name, _protocol, host, number: (b"found", (host, number)))
    assert look_up(None, ":7", None, "", 7) == (b"MIT-MAGIC-COOKIE-1", b"ours")
    assert look_up(None, ":0", None, "", 0) == (b"found", ("", 0))                    # the user's own
    assert look_up(None, "other:7", None, "other", 7) == (b"found", ("other", 7))     # another computer's


_TARGET = r'''
import os, sys
from Xlib import X, XK, display
log = open(sys.argv[1], "a", buffering=1)
d = display.Display()
screen = d.screen()
window = screen.root.create_window(40, 30, 320, 200, 0, screen.root_depth, X.InputOutput, X.CopyFromParent,
                                   background_pixel=0xE01020,
                                   event_mask=X.ExposureMask | X.KeyPressMask | X.ButtonPressMask)
window.set_wm_name("ac-xvfb-test")
window.change_property(d.intern_atom("_NET_WM_PID"), d.intern_atom("CARDINAL"), 32, [os.getpid()])
window.map()
gc = window.create_gc(foreground=0x10E020)
d.flush()
while True:
    event = d.next_event()
    if event.type == X.Expose:
        window.fill_rectangle(gc, 100, 100, 50, 40)
        d.flush()
    elif event.type == X.ButtonPress:
        log.write(f"click {event.event_x} {event.event_y} {event.detail}\n")
    elif event.type == X.KeyPress:
        index = 1 if event.state & X.ShiftMask else 0
        name = XK.keysym_to_string(d.keycode_to_keysym(event.detail, index)) or ""
        log.write(("ctrl+" if event.state & X.ControlMask else "") + name + "\n")
'''


def _poll(read, seconds: float = 15.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = read()
        if value:
            return value
        time.sleep(0.1)
    return read()


@pytest.mark.skipif(not _LIVE, reason="needs Linux with Xvfb")
def test_a_program_on_the_sessions_own_display_is_seen_clicked_and_typed_into(tmp_path):
    pytest.importorskip("Xlib")
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    script, log = tmp_path / "target.py", tmp_path / "events.log"
    script.write_text(_TARGET, encoding="utf-8")
    log.write_text("", encoding="utf-8")
    with BackgroundDesktop() as session:
        assert type(session).__name__ == "XvfbDesktop"
        authority = session._authority  # pylint: disable=protected-access  # reason: check it is the user's alone
        assert os.stat(authority).st_mode & 0o077 == 0
        session.launch([sys.executable, str(script), str(log)])
        window = _poll(lambda: next((w for w in session.windows() if w["title"] == "ac-xvfb-test"), None))
        assert window, session.windows()
        picture = session.capture(window["window"])
        assert picture.image.getpixel((5, 5)) == (0xE0, 0x10, 0x20)
        assert picture.image.getpixel((120, 120)) == (0x10, 0xE0, 0x20)
        assert not picture.blank
        session.click(window["window"], 10, 20)
        session.type_text(window["window"], "hi")
        session.press_key(window["window"], "ctrl+s")
        lines = _poll(lambda: [line for line in log.read_text(encoding="utf-8").splitlines() if line]
                      if "ctrl+s" in log.read_text(encoding="utf-8") else [])
        assert lines == ["click 10 20 1", "h", "i", "ctrl+s"]
        server = session._server  # pylint: disable=protected-access  # reason: check the close ends it
    assert server.poll() is not None
    assert not os.path.exists(authority)


def _typed_on_a_display_of_its_own(folder, number, together):
    """Open a session, drive its program at the same time as the others drive theirs; what the program was sent."""
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    log = folder / f"events-{number}.log"
    log.write_text("", encoding="utf-8")
    with BackgroundDesktop() as session:
        session.launch([sys.executable, str(folder / "target.py"), str(log)])
        window = _poll(lambda: next((w for w in session.windows() if w["title"] == "ac-xvfb-test"), None))
        assert window, session.windows()
        together.wait(60)                                   # every session is open and has its window
        for _ in range(5):
            session.type_text(window["window"], "abcd"[number] * 4)
            assert session.capture(window["window"]).image.getpixel((5, 5)) == (0xE0, 0x10, 0x20)
        session.press_key(window["window"], "ctrl+s")
        _poll(lambda: "ctrl+s" in log.read_text(encoding="utf-8"))
        assert len(session.windows()) == 1                  # no other session's program
    return log.read_text(encoding="utf-8").split()


@pytest.mark.skipif(not _LIVE, reason="needs Linux with Xvfb")
def test_sessions_at_once_each_see_and_drive_their_own_program(tmp_path, monkeypatch):
    display = pytest.importorskip("Xlib.display")
    connect, before, during = display.Display, dict(os.environ), []

    def connecting(*arguments):
        during.append(dict(os.environ) == before)
        return connect(*arguments)
    monkeypatch.setattr(display, "Display", connecting)
    (tmp_path / "target.py").write_text(_TARGET, encoding="utf-8")
    together = threading.Barrier(4)
    with ThreadPoolExecutor(4) as pool:
        sent = list(pool.map(lambda number: _typed_on_a_display_of_its_own(tmp_path, number, together), range(4)))
    assert sent == [[letter] * 20 + ["ctrl+s"] for letter in "abcd"]
    assert during == [True] * 4 and dict(os.environ) == before      # the rest of the process sees nothing of it
    assert not _xcookie._cookies


_OBEDIENT = '''
import sys, time
from je_auto_control.utils.state_page.publisher import StatePublisher
from je_auto_control.utils.state_page.subscriber import ControlSpec, ControlSubscriber
control = ControlSubscriber(ControlSpec({"speed": {"type": "int", "min": 0, "max": 10}}))
state, applied, speed = StatePublisher("obedient", 1), 0, 1
until = time.monotonic() + 60
while time.monotonic() < until:
    command = control.read()
    if command is not None and command.revision != applied:
        applied, speed = command.revision, command.fields.get("speed", speed)
    state.publish({"applied": applied, "speed": speed})
    time.sleep(0.02)
'''


@pytest.mark.skipif(not _LIVE, reason="needs Linux with Xvfb")
def test_a_program_is_told_what_to_do_and_answers(tmp_path):
    pytest.importorskip("Xlib")
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    script = tmp_path / "obedient.py"
    script.write_text(_OBEDIENT, encoding="utf-8")
    with BackgroundDesktop() as session:
        session.launch([sys.executable, str(script)])
        session.state({"applied": 0, "speed": 1}, timeout=30)
        told = session.control({"speed": 7})
        assert session.state({"applied": told["revision"]}, timeout=30).fields["speed"] == 7
        told = session.control({"speed": 70})               # outside what the program allows: heard, not done
        assert session.state({"applied": told["revision"]}, timeout=30).fields["speed"] == 7
        folders = [os.path.dirname(page._path)              # pylint: disable=protected-access  # reason: check the close
                   for page in session._controls_pages._pages.values()]
        assert folders and all(map(os.path.isdir, folders))
    assert not any(map(os.path.exists, folders))


@pytest.mark.skipif(not _LIVE, reason="needs Linux with Xvfb")
def test_a_client_without_the_cookie_cannot_reach_the_display(monkeypatch):
    xlib_display = pytest.importorskip("Xlib.display")
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    with BackgroundDesktop() as session:
        monkeypatch.delenv("XAUTHORITY", raising=False)
        monkeypatch.setenv("HOME", "/nonexistent")
        with pytest.raises(Exception):  # noqa: B017  # reason: python-Xlib raises its own types for a refusal
            xlib_display.Display(f":{session.number}")


def _atspi_ready() -> bool:
    if not _LIVE or shutil.which("zenity") is None or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    from je_auto_control.utils.accessibility.backends.linux_backend import _is_available
    return _is_available()


@pytest.mark.skipif(not _atspi_ready(), reason="needs Xvfb, zenity and an accessibility bus")
def test_a_gtk_program_is_read_and_driven_through_atspi():
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    with BackgroundDesktop() as session:
        session.launch(["zenity", "--entry", "--title=ac-atspi-test", "--text=Name"])
        window = _poll(lambda: next((w for w in session.windows() if w["title"] == "ac-atspi-test"), None))
        assert window, session.windows()
        field = _poll(lambda: next((c for c in session.controls(window["window"]) if c["role"] == "edit"), None))
        assert field["enabled"]
        assert session.set_text(window["window"], *field["center"], "typed by atspi")["done"] == "set_text"
        assert _poll(lambda: any(control["value"] == "typed by atspi"
                                 for control in session.controls(window["window"])))
        ok = next(c for c in session.controls(window["window"]) if c["role"] == "button" and c["name"] == "OK")
        assert session.invoke(window["window"], *ok["center"])["done"] == "invoke"
        # OK, not Cancel, was pressed: zenity ends with 0.
        assert _poll(lambda: session.processes()[0]["exit_code"] == 0)
