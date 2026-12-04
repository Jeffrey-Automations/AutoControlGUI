"""What the Linux background desktop needs that is only data: key names, AT-SPI roles, an Xauthority entry.

Kept apart from the modules that talk to X so it can be checked on every platform.
"""
import socket
import struct
from typing import Dict

#: The key names the library types with, as X keysym names.
KEY_NAMES: Dict[str, str] = {
    "enter": "Return", "return": "Return", "tab": "Tab", "escape": "Escape", "esc": "Escape",
    "backspace": "BackSpace", "back": "BackSpace", "bksp": "BackSpace", "delete": "Delete", "del": "Delete",
    "insert": "Insert", "ins": "Insert", "space": "space", "left": "Left", "right": "Right", "up": "Up",
    "down": "Down", "home": "Home", "end": "End", "pageup": "Prior", "pgup": "Prior", "prior": "Prior",
    "pagedown": "Next", "pgdn": "Next", "next": "Next", "menu": "Menu", "capslock": "Caps_Lock",
    **{f"f{number}": f"F{number}" for number in range(1, 25)},
}
#: A modifier's name and the key held for it.
MODIFIER_KEYSYMS: Dict[str, str] = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "win": "Super_L"}
#: Mouse buttons as X numbers them.
BUTTONS: Dict[str, int] = {"left": 1, "middle": 2, "right": 3}
#: AT-SPI role names, as the Windows side names the same controls.
ROLES: Dict[str, str] = {
    "push button": "button", "toggle button": "button", "text": "edit", "entry": "edit", "text box": "edit",
    "password text": "edit", "check box": "check_box", "radio button": "radio_button", "menu item": "menu_item",
    "frame": "window", "dialog": "window", "label": "text", "combo box": "combo_box", "list item": "list_item",
    "page tab": "tab_item", "page tab list": "tab", "tree item": "tree_item", "table cell": "data_item",
    "spin button": "spinner", "scroll bar": "scroll_bar", "tool bar": "tool_bar", "menu bar": "menu_bar",
    "status bar": "status_bar", "panel": "pane", "filler": "pane", "document web": "document",
}
_LATIN1_PRINTABLE = (range(0x20, 0x7F), range(0xA0, 0x100))
_UNICODE_KEYSYM = 0x01000000
_FAMILY_LOCAL, _FAMILY_WILD = 256, 65535
_COOKIE_NAME = b"MIT-MAGIC-COOKIE-1"


def role_name(atspi_role: str) -> str:
    """An AT-SPI role, spelled as the Windows side spells it."""
    return ROLES.get(atspi_role, atspi_role.replace(" ", "_"))


def char_keysym(character: str) -> int:
    """The X keysym that types one character (Latin-1 by its code, anything else as a Unicode keysym)."""
    code = ord(character)
    if character in "\r\n":
        return 0xFF0D                                    # Return
    if character == "\t":
        return 0xFF09                                    # Tab
    if any(code in printable for printable in _LATIN1_PRINTABLE):
        return code
    return _UNICODE_KEYSYM | code


def _field(data: bytes) -> bytes:
    return struct.pack(">H", len(data)) + data


def xauthority_entries(display_number: int, cookie: bytes) -> bytes:
    """An Xauthority file's bytes granting ``cookie`` for one display, by host name and for any host."""
    number = str(display_number).encode("ascii")
    host = socket.gethostname().encode("utf-8")
    return b"".join(struct.pack(">H", family) + _field(address) + _field(number) + _field(_COOKIE_NAME)
                    + _field(cookie) for family, address in ((_FAMILY_LOCAL, host), (_FAMILY_WILD, b"")))
