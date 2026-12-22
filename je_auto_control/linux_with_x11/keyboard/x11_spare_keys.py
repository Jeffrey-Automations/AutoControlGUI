"""Type characters the X keymap has no key for, by lending them a key the keyboard lacks."""
import atexit
import time
from collections import OrderedDict
from threading import Lock
from typing import Any, Dict, List, Optional

from je_auto_control.linux_with_x11.core.utils.x11_keymap import character_keysyms
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: How long a client is given to look a typed key up before the key means something else.
_SETTLE_S = 0.1


class SpareKeys:
    """Keycodes the keymap leaves empty, each bound to the character it was last lent to.

    A program turns a key press into a character by asking the server's keymap
    when it gets round to the event, so a binding has to outlive the press.
    Bindings therefore stay until their key is needed for another character,
    the longest unused one first, and are cleared when the process ends.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._lent: "OrderedDict[str, int]" = OrderedDict()
        self._used_at: Dict[int, float] = {}
        self._display: Any = None

    def key_for(self, display: Any, character: str) -> Optional[int]:
        """The keycode that types ``character`` now, or ``None`` when no key is spare."""
        keysym = character_keysyms(character)[0]
        with self._lock:
            keycode = self._lent.pop(character, None)
            if keycode is None or _bound(display, keycode) != keysym:
                keycode = self._lend(display, keysym)
            if keycode is None:
                return None
            self._lent[character] = keycode
            self._used_at[keycode] = time.monotonic()
            return keycode

    def _lend(self, display: Any, keysym: int) -> Optional[int]:
        """Bind ``keysym`` to an empty key, or to the one unused for longest."""
        keycode = _empty_key(display)
        if keycode is None:
            if not self._lent:
                return None
            _character, keycode = self._lent.popitem(last=False)
            self._settle(keycode)
        if self._display is None:
            atexit.register(self.release)
        self._display = display
        _bind(display, keycode, keysym)
        return keycode

    def _settle(self, keycode: int) -> None:
        remaining = self._used_at.get(keycode, 0.0) + _SETTLE_S - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)

    def release(self) -> None:
        """Empty every key that is still lent, once the last character typed has been read."""
        with self._lock:
            lent, self._lent = self._lent, OrderedDict()
            for character, keycode in lent.items():
                self._settle(keycode)
                try:
                    if _bound(self._display, keycode) == character_keysyms(character)[0]:
                        _bind(self._display, keycode, 0)
                except Exception as error:  # noqa: BLE001  # reason: runs at exit; the display may be gone
                    autocontrol_logger.debug("X11 spare key %s not cleared: %r", keycode, error)
                    return


def _rows(display: Any, first: int, count: int) -> List[List[int]]:
    """The server's current keysyms per keycode; the library's own copy goes stale."""
    return [list(row) for row in display.get_keyboard_mapping(first, count)]


def _bound(display: Any, keycode: int) -> int:
    row = _rows(display, keycode, 1)[0]
    return int(row[0]) if row else 0


def _bind(display: Any, keycode: int, keysym: int) -> None:
    # Both levels, so a Shift someone holds does not change the character.
    display.change_keyboard_mapping(keycode, [(keysym, keysym)])
    display.sync()


def _empty_key(display: Any) -> Optional[int]:
    """The highest keycode with no keysym on any level, or ``None``."""
    first = int(display.display.info.min_keycode)
    count = int(display.display.info.max_keycode) - first + 1
    rows = _rows(display, first, count)
    return next((first + index for index in range(len(rows) - 1, -1, -1) if not any(rows[index])), None)


#: The keys this process has lent out.
spare_keys = SpareKeys()
