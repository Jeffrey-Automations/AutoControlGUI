"""Find the key, and the modifiers held with it, that type a character under the server's keymap."""
from typing import Any, NamedTuple, Optional, Tuple

#: X names a character outside Latin-1 by this base plus its code point.
_UNICODE_KEYSYM_BASE = 0x01000000
#: Characters layouts still name by an older keysym than the Unicode one.
_LEGACY_KEYSYMS = {"€": 0x20AC}
#: The third-level chooser (AltGr on most European layouts).
_ISO_LEVEL3_SHIFT = 0xFE03
#: Columns of the core keymap the first layout group occupies, as
#: ``(column, Shift held, AltGr held)``. Columns 2 and 3 belong to a second
#: group, which only a group switch reaches.
_LEVELS = ((0, False, False), (1, True, False), (4, False, True), (5, True, True))


class LayoutKey(NamedTuple):
    """One key press that types a character: the key, and what is held with it."""

    keycode: int
    shift: bool
    #: Keycode of the third-level chooser to hold, or ``None``.
    level3_key: Optional[int]


def character_keysyms(character: str) -> Tuple[int, ...]:
    """The keysyms a keymap may name ``character`` by, the usual one first."""
    point = ord(character[0])
    if 0x20 <= point <= 0x7E or 0xA0 <= point <= 0xFF:
        return (point,)
    legacy = _LEGACY_KEYSYMS.get(character[0])
    return (_UNICODE_KEYSYM_BASE | point,) if legacy is None else (_UNICODE_KEYSYM_BASE | point, legacy)


def layout_key(display: Any, character: str) -> Optional[LayoutKey]:
    """The key press that types ``character`` on ``display``, or ``None`` when no key does.

    Asked of the server rather than assumed from a US keyboard: ``?`` is
    Shift with the ``/`` key there, Shift with the ``ß`` key in German, and
    ``@`` is AltGr with ``q``.
    """
    for keysym in character_keysyms(character):
        keycode = int(display.keysym_to_keycode(keysym))
        key = _press_for(display, keysym, keycode) if keycode else None
        if key is not None:
            return key
    return None


def _press_for(display: Any, keysym: int, keycode: int) -> Optional[LayoutKey]:
    """The modifiers under which ``keycode`` gives ``keysym``; ``None`` when no reachable level does."""
    level = next((level for level in _LEVELS if display.keycode_to_keysym(keycode, level[0]) == keysym), None)
    if level is None:
        return None
    _column, shift, level3 = level
    if not level3:
        return LayoutKey(keycode, shift, None)
    chooser = int(display.keysym_to_keycode(_ISO_LEVEL3_SHIFT))
    return LayoutKey(keycode, shift, chooser) if chooser else None
