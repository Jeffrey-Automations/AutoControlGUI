"""X11, uinput and macOS backend defects from the 2026-09-24 audit (fakes; nothing reaches the desktop).

uinput typed X keycodes as evdev codes (``a`` sent ``KEY_L``); the X11
send-to-window helpers sent two presses; an unbound key sent keycode 0 and
reported success; recorded wheel events became ``None`` actions; macOS media
keys used the shift flag as the key-down flag; a failing Quartz call was
swallowed; an unknown button posted nothing silently; the event tap was
re-enabled through the wrong handle.
"""
import sys
from types import SimpleNamespace

import pytest

from je_auto_control.utils.exception.exceptions import (
    AutoControlKeyboardException, AutoControlMouseException,
)


def test_uinput_types_the_evdev_code_for_an_x_keycode(monkeypatch):
    if not sys.platform.startswith("linux"):
        pytest.skip("uinput is Linux-only (its module loads libc.so.6)")
    from je_auto_control.linux_with_x11.uinput import keyboard
    emitted = []
    monkeypatch.setattr(keyboard, "emit", lambda *args: emitted.append(args))
    keyboard.press_key(38)            # X keycode of "a" on an evdev keymap
    keyboard.release_key(38)
    assert emitted == [(keyboard.EV_KEY, 30, 1), (keyboard.EV_KEY, 30, 0)]   # KEY_A
    with pytest.raises(AutoControlKeyboardException):
        keyboard.press_key(3)         # below the X server's reserved range


def _needs_x11():
    """Skip unless the X11 backend can load (Linux with a reachable X server)."""
    if not sys.platform.startswith("linux"):
        pytest.skip("X11 backend")
    try:
        from je_auto_control.linux_with_x11.keyboard import x11_linux_keyboard_control  # noqa: F401
    except Exception as error:  # noqa: BLE001  # reason: no X server here; the skip says why
        pytest.skip(f"X11 backend not importable: {error!r}")


class _Window:
    """Stands in for the X window: python-xlib packs it through ``__resource__``."""

    def __init__(self):
        self.sent = []

    def __resource__(self):
        return 7

    __window__ = __resource__

    def send_event(self, event, propagate=False, event_mask=0):
        self.sent.append((event.type, event_mask))


def test_x11_send_to_window_sends_press_then_release(monkeypatch):
    _needs_x11()
    from Xlib import X
    from je_auto_control.linux_with_x11.keyboard import x11_linux_keyboard_control as keyboard
    from je_auto_control.linux_with_x11.mouse import x11_linux_mouse_control as mouse
    window = _Window()
    for module in (keyboard, mouse):
        display = SimpleNamespace(create_resource_object=lambda _kind, _id: window,
                                  flush=lambda: None, screen=lambda: SimpleNamespace(root=window))
        monkeypatch.setattr(module, "get_display", lambda: display)
    keyboard.send_key_event_to_window(7, 38)
    mouse.send_mouse_event_to_window(7, 1)       # x / y default to None
    assert [kind for kind, _mask in window.sent] == [
        X.KeyPress, X.KeyRelease, X.ButtonPress, X.ButtonRelease]
    assert all(mask for _kind, mask in window.sent)


def test_x11_refuses_an_unbound_keycode():
    _needs_x11()
    from je_auto_control.linux_with_x11.keyboard import x11_linux_keyboard_control as keyboard
    with pytest.raises(AutoControlKeyboardException):
        keyboard.press_key(0)


def test_recorded_wheel_events_are_not_none_actions(monkeypatch):
    _needs_x11()
    from je_auto_control.linux_with_x11.record import x11_linux_record as record

    def capture(queue):
        for button, x, y in ((4, 10, 20), (5, 10, 20), (1, 30, 40)):
            queue.put((4, button, x, y, 1000))
            queue.put((5, button, x, y, 1001))

    monkeypatch.setattr(record, "x11_linux_record", capture)
    monkeypatch.setattr(record, "x11_linux_wait_until_observing", lambda _timeout: True)
    monkeypatch.setattr(record, "x11_linux_stop_record", lambda: None)
    recorder = record.X11LinuxRecorder()
    recorder.record()
    assert list(recorder.stop_record().queue) == [("AC_mouse_left", 30, 40)]


def test_uinput_scroll_follows_the_sign(monkeypatch):
    _needs_x11()
    from je_auto_control.linux_with_x11.uinput import mouse
    emitted = []
    monkeypatch.setattr(mouse, "emit", lambda *args: emitted.append(args))
    mouse.scroll(-2, int(mouse.x11_linux_scroll_direction_up))
    mouse.scroll(0, int(mouse.x11_linux_scroll_direction_up))
    assert emitted == [(mouse.EV_REL, mouse.REL_WHEEL, -1)] * 2


def _needs_macos():
    if sys.platform != "darwin":
        pytest.skip("macOS backend")


def test_a_media_key_press_and_release_are_different_events(monkeypatch):
    _needs_macos()
    import AppKit
    import Quartz
    from je_auto_control.osx.keyboard import osx_keyboard as keyboard
    posted = []
    monkeypatch.setattr(Quartz, "CGEventPost", lambda _tap, event: posted.append(event))
    keyboard.press_key("key_play", False)
    keyboard.release_key("key_play", False)
    states = [(AppKit.NSEvent.eventWithCGEvent_(event).data1() >> 8) & 0xFF for event in posted]
    assert states == [0xA, 0xB]


def test_a_failing_quartz_call_is_a_keyboard_error(monkeypatch):
    _needs_macos()
    import Quartz
    from je_auto_control.osx.keyboard import osx_keyboard as keyboard

    def refuse(*_args):
        raise ValueError("bad keycode")

    monkeypatch.setattr(Quartz, "CGEventCreateKeyboardEvent", refuse)
    with pytest.raises(AutoControlKeyboardException):
        keyboard.press_key(5, False)


def test_an_unknown_mouse_button_is_refused():
    _needs_macos()
    from je_auto_control.osx.mouse import osx_mouse as mouse
    with pytest.raises(AutoControlMouseException):
        mouse.press_mouse(10, 10, 99)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the uinput module loads glibc on import")
def test_a_uinput_click_commits_the_press_before_the_release(monkeypatch):
    """Both edges in one SYN frame: libinput compares frames, saw no change, and lost the click."""
    import importlib
    import struct
    import types
    stub = types.ModuleType("x11_linux_mouse_control")
    stub.position = lambda: (0, 0)
    for index, name in enumerate(("left", "middle", "right"), start=1):
        setattr(stub, f"x11_linux_mouse_{name}", index)
    for index, name in enumerate(("up", "down", "left", "right"), start=4):
        setattr(stub, f"x11_linux_scroll_direction_{name}", index)
    backend = "je_auto_control.linux_with_x11.mouse.x11_linux_mouse_control"
    package = "je_auto_control.linux_with_x11.uinput.mouse"
    monkeypatch.setitem(sys.modules, backend, stub)
    monkeypatch.delitem(sys.modules, package, raising=False)
    mouse = importlib.import_module(package)
    from je_auto_control.linux_with_x11.uinput import _device
    written = []
    monkeypatch.setattr(_device, "_ensure_fd", lambda: 3)
    monkeypatch.setattr(_device.os, "write", lambda fd, data: written.append(data))
    try:
        mouse.click_mouse(1)
    finally:
        sys.modules.pop(package, None)
    events = [struct.unpack("@llHHi", data)[2:] for data in written]
    syn = (_device.EV_SYN, _device.SYN_REPORT, 0)
    assert events == [(_device.EV_KEY, _device.BTN_LEFT, 1), syn,
                      (_device.EV_KEY, _device.BTN_LEFT, 0), syn]
