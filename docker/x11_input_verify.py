"""Verify what typing, hotkeys, drags and shallow visuals do on a real X server.

The unit tests drive these through a stub of python-Xlib, and a stub answers
what its author believed the library does. Whether a capital letter arrives as
a capital, whether the server gives a hotkey to a second client, and what two
bytes of a 16-bit pixel mean are the server's to say, so this asks it.

Run with ``--keymap NAME`` it types under the keymap the session has loaded
(``entrypoint-x11.sh`` loads one per run: the key table is read once per
process); with ``--visual`` it reads pixels off the server ``DISPLAY`` names.
Without either it checks hotkeys, posted keys and drags. It shares the harness
in ``x11_verify``: same session, same tally, one exit status.
"""
from __future__ import annotations

import argparse
import os
import re
import string
import subprocess  # nosec B404  # reason: argv lists of fixed tool names, no shell
import sys
import threading
import time
from typing import Any, Callable, List, Optional

from x11_verify import EventTester, _assert_eq, _assert_true, _run, check, note, summarise

#: Everything a US keyboard types with at most Shift, which is also what
#: every other Latin layout can type one way or another.
ASCII = string.ascii_letters + string.digits + string.punctuation

#: Characters each layout has a key for and a US keyboard has not.
NATIONAL = {"us": "", "de": "äöüßÄÖÜ§€", "fr": "éèàùç§€"}

#: No Latin keyboard has these; the last is outside the Basic Multilingual Plane.
FOREIGN = "中文字жλ—😀"
#: More distinct characters than a keymap has unused keys, so keys are lent again.
MANY = "".join(chr(0x4E00 + offset) for offset in range(120))

#: Keys that only choose which character the next key types.
_LEVEL_KEYS = {"Shift_L", "Shift_R", "ISO_Level3_Shift", "Mode_switch"}

_HOTKEY = "ctrl+alt+h"
_HOTKEY_XDOTOOL = "ctrl+alt+h"


def _character(keysym_name: str) -> str:
    """The character a keysym name stands for, as xev printed it."""
    from Xlib import XK

    XK.load_keysym_group("latin1")
    keysym = XK.string_to_keysym(keysym_name)
    if keysym_name == "EuroSign":
        return "€"
    if re.fullmatch(r"U[0-9A-Fa-f]{4,8}", keysym_name):
        return chr(int(keysym_name[1:], 16))
    return chr(keysym) if 0x20 <= keysym <= 0xFF else f"<{keysym_name}>"


def _typed(tester: EventTester, count: int) -> str:
    """The text ``count`` character keys delivered, level keys left out."""
    typed: List[str] = []
    while len(typed) < count:
        name = tester.collect("KeyPress")[0]["keysym"]
        if name not in _LEVEL_KEYS:
            typed.append(_character(name))
    return "".join(typed)


def _keymap_loaded(keymap: str) -> str:
    """Two keys must carry this layout's characters, or the pass proves nothing about it."""
    from Xlib import display

    connection = display.Display()
    try:
        # Keycode 24 is Q on a US keyboard and A on a French one; 21 is '=' or an acute accent.
        found = (chr(connection.keycode_to_keysym(24, 0)), connection.keycode_to_keysym(21, 0) == ord("="))
    finally:
        connection.close()
    return _assert_eq(found, {"us": ("q", True), "de": ("q", False), "fr": ("a", True)}[keymap])


def check_typing(tester: EventTester, keymap: str) -> None:
    """``write`` must put the same characters into a client as it was given."""
    from je_auto_control import type_keyboard, write

    check(f"[{keymap}] the server has this keymap", lambda: _keymap_loaded(keymap))

    def _delivers(text: str) -> str:
        tester.flush()
        write(text)
        got = _typed(tester, len(text))
        wrong = "".join(f" {want!r}->{have!r}" for want, have in zip(text, got) if want != have)
        _assert_true(got == text, f"wrong characters:{wrong}")
        _assert_true(not tester.buffered("KeyPress", 0.2), "more keys arrived than were typed")
        return f"{len(text)} characters"
    check(f"[{keymap}] write() delivers letters and digits",
          lambda: _delivers(string.ascii_letters + string.digits))
    for mark in range(0, len(string.punctuation), 8):
        marks = string.punctuation[mark:mark + 8]
        check(f"[{keymap}] write() delivers {marks}", lambda marks=marks: _delivers(marks))
    if NATIONAL.get(keymap):
        check(f"[{keymap}] write() delivers {NATIONAL[keymap]}", lambda: _delivers(NATIONAL[keymap]))

    check(f"[{keymap}] write() delivers characters no key has", lambda: _delivers(FOREIGN))
    check(f"[{keymap}] write() delivers more of them than there are spare keys", lambda: _delivers(MANY))

    def _control_keys() -> str:
        tester.flush()
        write("a\b\t\r\n")
        names = [event["keysym"] for event in tester.collect("KeyPress", 4)]
        return _assert_eq(names, ["a", "BackSpace", "Tab", "Return"])
    check(f"[{keymap}] backspace, tab and a line ending arrive as their keys", _control_keys)

    def _shifted_key() -> str:
        tester.flush()
        type_keyboard("a", is_shift=True)
        return _assert_eq(_typed(tester, 1), "A")
    check(f"[{keymap}] type_keyboard(is_shift=True) types the shifted character", _shifted_key)


def check_toolkit(keymap: str) -> None:
    """A real GTK entry must end up with the text, not only a window that prints events."""
    from je_auto_control import find_window, focus_window, write

    text = "Hi ^`~@#€é " + FOREIGN

    def _entry() -> str:
        # zenity from this image; no shell, no user input.
        with subprocess.Popen(["zenity", "--entry", "--title", "autocontrol-entry"],  # nosec B603 B607  # nosemgrep
                              env={**os.environ, "LC_ALL": "C.UTF-8"},
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as dialog:
            try:
                _wait(lambda: find_window("autocontrol-entry") is not None, "zenity never showed its entry", 20.0)
                focus_window("autocontrol-entry")
                time.sleep(0.5)  # the entry takes the focus a moment after its window does
                write(text + "\n")
                shown = dialog.communicate(timeout=8)[0].decode("utf-8").rstrip("\n")
            finally:
                dialog.kill()
        return _assert_eq(shown, text)
    check(f"[{keymap}] a GTK entry receives the same text", _entry)


def check_posted_keys(tester: EventTester, keymap: str) -> None:
    """A posted character must carry the state its level needs."""
    import je_auto_control as ac

    def _posted(character: str) -> str:
        tester.flush()
        _assert_true(ac.post_key_to_window("Event Tester", character), "post_key_to_window reported failure")
        return _assert_eq(_character(tester.collect("KeyPress")[0]["keysym"]), character)
    for character in "aZ5%?":
        check(f"[{keymap}] post_key_to_window({character!r}) arrives as {character!r}",
              lambda character=character: _posted(character))


# --- hotkeys ----------------------------------------------------------------


class _Backend:
    """The real X11 hotkey backend on its own thread, with one binding."""

    def __init__(self, combo: str) -> None:
        from je_auto_control.utils.hotkey.backends.linux_backend import LinuxHotkeyBackend
        from je_auto_control.utils.hotkey.hotkey_daemon import BackendContext, HotkeyBinding

        self.fired: List[str] = []
        self.backend = LinuxHotkeyBackend()
        self._stop = threading.Event()
        binding = HotkeyBinding("verify", combo, "unused.json")
        context = BackendContext(self._stop, lambda: [binding], self.fired.append)
        self._binding = binding
        self._thread = threading.Thread(target=self.backend.run_forever, args=(context,), daemon=True)

    def __enter__(self) -> "_Backend":
        self._thread.start()
        _wait(lambda: self.registered or self.refused, "the backend decided nothing about the hotkey")
        return self

    def __exit__(self, *_exception: Any) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    @property
    def registered(self) -> bool:
        """Whether the backend holds the combination."""
        return "verify" in self.backend._registered  # noqa: SLF001  # reason: no public view of the grabs

    @property
    def refused(self) -> bool:
        """Whether the backend gave up on the combination."""
        return self.backend._failed.blocked(self._binding)  # noqa: SLF001  # reason: same


def _wait(condition: Callable[[], bool], message: str, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() >= deadline:
            raise AssertionError(message)
        time.sleep(0.02)


def _can_grab(modifiers: int, keycode: int) -> bool:
    """Whether another client may grab the combination now (and let go of it)."""
    from Xlib import X, display, error

    connection = display.Display()
    try:
        caught = error.CatchError(error.BadAccess)
        root = connection.screen().root
        root.grab_key(keycode, modifiers, True, X.GrabModeAsync, X.GrabModeAsync, onerror=caught)
        connection.sync()
        return caught.get_error() is None
    finally:
        connection.close()


def check_hotkeys() -> None:
    """A bound hotkey fires, a taken one is refused, and nothing stays grabbed."""
    from Xlib import X, display
    from je_auto_control.utils.hotkey.backends.linux_backend import _combo_to_x11

    modifiers, keycode = _combo_to_x11(_HOTKEY)
    variants = [modifiers | extra for extra in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)]

    def _fires() -> str:
        with _Backend(_HOTKEY) as running:
            _assert_true(running.registered, "the backend refused a free combination")
            _run(["xdotool", "key", _HOTKEY_XDOTOOL])
            _wait(lambda: bool(running.fired), "the hotkey never fired")
            _assert_true(not _can_grab(modifiers, keycode), "the server would give the key to someone else")
        return f"fired {len(running.fired)}x"
    check("a bound hotkey is grabbed and fires", _fires)
    check("stopping the backend releases every variant",
          lambda: _assert_eq([_can_grab(mask, keycode) for mask in variants], [True] * 4))

    def _conflict() -> str:
        # Taking only the *last* variant means the first three succeed first,
        # so this is also what proves they are given back.
        holder = display.Display()
        try:
            holder.screen().root.grab_key(keycode, variants[-1], True, X.GrabModeAsync, X.GrabModeAsync)
            holder.sync()
            with _Backend(_HOTKEY) as running:
                _assert_true(running.refused and not running.registered, "a taken combination was reported as held")
                free = [_can_grab(mask, keycode) for mask in variants]
            _assert_eq(free, [True, True, True, False])
        finally:
            holder.close()
        return "refused, and the variants grabbed first were released"
    check("a hotkey another client holds is refused and rolled back", _conflict)


def check_drag(tester: EventTester) -> None:
    """Moves between a press and a release arrive with the button held."""
    from je_auto_control import press_mouse, release_mouse, set_mouse_position

    x, y = tester.centre()

    def _drag() -> str:
        set_mouse_position(x, y)
        tester.buffered("MotionNotify")  # let the move to the start arrive before forgetting it
        tester.flush()
        press_mouse("mouse_left")
        set_mouse_position(x + 30, y + 20)
        release_mouse("mouse_left")
        _assert_eq(tester.collect("ButtonPress")[0]["root"], (x, y))
        motion = tester.collect("MotionNotify")[0]
        _assert_eq(motion["root"], (x + 30, y + 20))
        _assert_eq(motion["state"] & 0x100, 0x100)
        return _assert_eq(tester.collect("ButtonRelease")[0]["root"], (x + 30, y + 20))
    check("a drag moves with button 1 held", _drag)


# --- shallow visuals --------------------------------------------------------


def check_visual() -> None:
    """``get_pixel`` on a 15- or 16-bit server gives the colour the server names."""
    from Xlib import display
    from je_auto_control import get_pixel

    connection = display.Display()
    screen = connection.screen()
    note(f"root depth {screen.root_depth}")
    window = screen.root

    def _pixel(red: int, green: int, blue: int) -> str:
        # The server picks the nearest colour it can show and says which:
        # that answer, not the request, is what the pixel must read as.
        colour = screen.default_colormap.alloc_color(red * 257, green * 257, blue * 257)
        window.change_attributes(background_pixel=colour.pixel)
        window.clear_area(0, 0, 0, 0)
        connection.sync()
        shown = tuple(channel >> 8 for channel in (colour.red, colour.green, colour.blue))
        read = tuple(get_pixel(20, 20))
        _assert_true(all(abs(got - want) <= 1 for got, want in zip(read, shown)), f"read {read}, server shows {shown}")
        return f"{read}"
    for rgb in ((255, 0, 0), (0, 255, 0), (0, 0, 255), (18, 52, 86), (171, 205, 239)):
        check(f"[depth {screen.root_depth}] get_pixel reads {rgb}", lambda rgb=rgb: _pixel(*rgb))
    connection.close()


def _parse(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keymap", help="type under this already loaded keymap")
    parser.add_argument("--visual", action="store_true", help="read pixels on this display's visual")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    """Run the requested part; return the number of failed checks."""
    options = _parse(argv)
    if options.visual:
        check_visual()
        return summarise()
    with EventTester() as tester:
        if options.keymap:
            check_typing(tester, options.keymap)
            check_posted_keys(tester, options.keymap)
        else:
            check_drag(tester)
    if options.keymap:
        check_toolkit(options.keymap)
    else:
        check_hotkeys()
    return summarise()


if __name__ == "__main__":
    sys.exit(main())
