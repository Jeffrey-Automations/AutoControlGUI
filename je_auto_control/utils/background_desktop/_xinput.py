"""Clicks, text and keys on a session's Xvfb display, through its XTEST extension.

XTEST moves the pointer and presses keys of *that* display, an X server the session started for itself:
the user's own pointer and keyboard are another server's and are never touched. A character the display's
keyboard map has no key for (anything past Latin-1, say) is typed by giving a spare keycode that keysym
for the moment, as ``xdotool`` does. Every function runs on the session's thread, which owns the display.
"""
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from je_auto_control.utils.background_desktop._x11_names import (
    BUTTONS, KEY_NAMES, MODIFIER_KEYSYMS, char_keysym,
)
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

if sys.platform != "linux":
    raise ImportError("the Xvfb background desktop is Linux's")

from Xlib import X, XK  # noqa: E402  # reason: only after the platform check
from Xlib.ext import xtest  # noqa: E402  # reason: only after the platform check

#: How long a client is given to read a keyboard map that was just changed.
_REMAP_SETTLE_S = 0.02


def keysym_of(name: str) -> int:
    """The keysym of a key name (``enter``, ``f5``, ``a``, ``Prior`` …)."""
    lowered = name.lower()
    if lowered in KEY_NAMES:
        return XK.string_to_keysym(KEY_NAMES[lowered])
    if len(name) == 1:
        return char_keysym(name)
    keysym = XK.string_to_keysym(name)
    if not keysym:
        raise BackgroundDesktopError(f"unknown key {name!r}")
    return keysym


class Keyboard:
    """Types keysyms on one display, mapping a spare keycode for those its keyboard has no key for."""

    def __init__(self, display: Any) -> None:
        self._display = display
        self._spare: Optional[int] = None

    def _spare_keycode(self) -> int:
        if self._spare is None:
            first = self._display.display.info.min_keycode
            count = self._display.display.info.max_keycode - first + 1
            mapping = self._display.get_keyboard_mapping(first, count)
            empty = [first + index for index, syms in enumerate(mapping) if not any(syms)]
            if not empty:
                raise BackgroundDesktopError("the display's keyboard has no spare key to type this character with")
            self._spare = empty[-1]
        return self._spare

    def _keycode(self, keysym: int) -> Tuple[int, bool]:
        """The keycode that types ``keysym``, and whether Shift is needed for it."""
        code = self._display.keysym_to_keycode(keysym)
        if code:
            return code, self._display.keycode_to_keysym(code, 0) != keysym
        spare = self._spare_keycode()
        self._display.change_keyboard_mapping(spare, [(keysym, keysym)])
        self._display.sync()
        time.sleep(_REMAP_SETTLE_S)
        return spare, False

    def _press(self, code: int, down: bool) -> None:
        xtest.fake_input(self._display, X.KeyPress if down else X.KeyRelease, code)

    def tap(self, keysym: int, held: Sequence[int] = ()) -> None:
        """Press and release one keysym with the ``held`` keysyms pressed around it."""
        held_codes = [self._keycode(modifier)[0] for modifier in held]
        code, shifted = self._keycode(keysym)
        if shifted:
            held_codes.append(self._keycode(XK.string_to_keysym("Shift_L"))[0])
        for held_code in held_codes:
            self._press(held_code, True)
        self._press(code, True)
        self._press(code, False)
        for held_code in reversed(held_codes):
            self._press(held_code, False)
        self._display.sync()

    def type_text(self, text: str) -> int:
        """Type every character of ``text``; how many were typed."""
        for character in text.replace("\r\n", "\n"):
            self.tap(char_keysym(character))
        return len(text)

    def press(self, name: str, modifiers: Sequence[str]) -> List[str]:
        """Press a named key with modifiers (``ctrl``, ``shift``, ``alt``, ``win``) held."""
        held = [XK.string_to_keysym(MODIFIER_KEYSYMS[modifier]) for modifier in modifiers]
        self.tap(keysym_of(name), held)
        return list(modifiers)


def click(display: Any, x: int, y: int, button: str, double: bool) -> Dict[str, Any]:
    """Move the display's pointer to (``x``, ``y``) of its screen and click there."""
    if button not in BUTTONS:
        raise BackgroundDesktopError(f"unknown mouse button {button!r}; use one of {sorted(BUTTONS)}")
    xtest.fake_input(display, X.MotionNotify, x=x, y=y)
    for _ in range(2 if double else 1):
        xtest.fake_input(display, X.ButtonPress, BUTTONS[button])
        xtest.fake_input(display, X.ButtonRelease, BUTTONS[button])
    display.sync()
    return {"screen_point": [x, y], "button": button, "double": double}
