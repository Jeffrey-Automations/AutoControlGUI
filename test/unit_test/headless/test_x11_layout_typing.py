"""``write`` asks the X keymap which key types a character. No Qt, no X server.

The key table holds one keycode per name, so on a German keyboard ``?``
pressed the ``ß`` key bare and ``@`` pressed ``q``: the wrong character, with
success reported. ``docker/x11_input_verify.py`` types every ASCII character
into a real client under three layouts; this holds the same rule everywhere.
"""
import importlib.util
import pathlib

import pytest

from headless import _xlib_stub
from je_auto_control.linux_with_x11.core.utils import x11_keymap
from je_auto_control.linux_with_x11.core.utils.x11_keymap import LayoutKey, layout_key
from je_auto_control.utils.exception.exceptions import AutoControlKeyboardException
from je_auto_control.wrapper import auto_control_keyboard as keyboard_module

_LEVEL3 = 0xFE03
#: Keycode -> core keymap columns: two for the group, two for a second group, then AltGr's two.
_GERMAN = {
    20: (0xDF, 0x3F, 0xDF, 0x3F, 0x5C),        # ß ? . . backslash
    24: (0x71, 0x51, 0x71, 0x51, 0x40),        # q Q . . @
    26: (0x65, 0x45, 0x65, 0x45, 0x20AC),      # e E . . €
    92: (_LEVEL3,),
}


@pytest.fixture
def german():
    display = _xlib_stub.Display()
    display.keymap = dict(_GERMAN)
    for keycode, columns in _GERMAN.items():
        for keysym in columns:
            display.keycodes.setdefault(keysym, keycode)
    return display


@pytest.mark.parametrize("character, expected", [
    ("q", LayoutKey(24, False, None)),
    ("Q", LayoutKey(24, True, None)),
    ("?", LayoutKey(20, True, None)),
    ("ß", LayoutKey(20, False, None)),
    ("@", LayoutKey(24, False, 92)),
    ("€", LayoutKey(26, False, 92)),
    ("中", None),
])
def test_a_character_is_found_on_its_own_level(german, character, expected):
    assert layout_key(german, character) == expected


def test_a_character_only_a_second_group_has_is_not_offered(german):
    # Reaching it needs a group switch, so its key would type something else.
    german.keymap[40] = (0x64, 0x44, 0xF0, 0xD0)
    german.keycodes[0xF0] = 40
    assert layout_key(german, "ð") is None


def test_a_third_level_without_a_chooser_key_is_not_offered(german):
    del german.keycodes[_LEVEL3]
    assert layout_key(german, "@") is None


def test_the_x11_table_types_a_backspace_for_its_character(monkeypatch):
    _xlib_stub.install(monkeypatch)
    monkeypatch.setattr("je_auto_control.utils.platform_id.is_x11_unix", lambda: True)
    # It named the backslash key, so write("\\b") typed a backslash.
    source = pathlib.Path(x11_keymap.__file__).with_name("x11_linux_vk.py")
    spec = importlib.util.spec_from_file_location("x11_linux_vk_under_test", source)
    x11_linux_vk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(x11_linux_vk)
    symbols = {key.public_name: key.symbol for key in x11_linux_vk._KEY_SYMBOLS}
    assert symbols["\b"] == symbols["backspace"] == "BackSpace"
    assert symbols["\\"] == "backslash"


class _LayoutBackend:
    """A keyboard backend that can ask its keymap, recording what goes down and up."""

    def __init__(self, display):
        self.display, self.events = display, []

    def key_for_character(self, character):
        return layout_key(self.display, character)

    def press_key(self, keycode):
        self.events.append(("down", keycode))

    def release_key(self, keycode):
        self.events.append(("up", keycode))


@pytest.fixture
def backend(monkeypatch, german):
    fake = _LayoutBackend(german)
    monkeypatch.setattr(keyboard_module, "keyboard", fake)
    monkeypatch.setattr(keyboard_module, "keyboard_keys_table",
                        {"shift": 50, "?": 20, "@": 24, "q": 24, "return": 36, "\x08": 22, "中": 99}, raising=False)
    monkeypatch.setattr(keyboard_module.sys, "platform", "linux")
    monkeypatch.setattr(keyboard_module, "is_windows", lambda: False)
    monkeypatch.setattr(keyboard_module, "is_x11_unix", lambda: True)
    return fake


@pytest.mark.parametrize("text, events", [
    ("q", [("down", 24), ("up", 24)]),
    ("?", [("down", 50), ("down", 20), ("up", 20), ("up", 50)]),
    ("@", [("down", 92), ("down", 24), ("up", 24), ("up", 92)]),
    ("\n", [("down", 36), ("up", 36)]),
    ("\b", [("down", 22), ("up", 22)]),
])
def test_write_holds_what_the_level_needs(backend, text, events):
    keyboard_module.write(text)
    assert backend.events == events


def test_write_refuses_a_character_the_keymap_cannot_type(backend):
    # The table still names a key for it; that key would type something else.
    with pytest.raises(AutoControlKeyboardException):
        keyboard_module.write("中")
    assert backend.events == []


def test_the_level_key_is_released_when_the_press_fails(backend, monkeypatch):
    def press(keycode):
        if keycode == 24:
            raise OSError("gone")
        backend.events.append(("down", keycode))
    monkeypatch.setattr(backend, "press_key", press)
    with pytest.raises(AutoControlKeyboardException):
        keyboard_module.write("@")
    assert backend.events == [("down", 92), ("up", 92)]
