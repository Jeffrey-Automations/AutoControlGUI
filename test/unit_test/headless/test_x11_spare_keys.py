"""Characters no key types are lent an unused X keycode. No Qt, no X server.

``docker/x11_input_verify.py`` types them into a real client and a GTK entry;
these hold the bookkeeping: which key is lent, when it is lent again, and
that the keymap is left as it was found.
"""
import types

import pytest

from je_auto_control.linux_with_x11.keyboard import x11_spare_keys
from je_auto_control.linux_with_x11.keyboard.x11_spare_keys import SpareKeys

_ZHONG, _WEN, _ZI = "中", "文", "字"


class _Display:
    """A keymap from keycode 8 on, as the server holds it."""

    def __init__(self, rows):
        self.rows = [list(row) for row in rows]
        self.changes = []
        info = types.SimpleNamespace(min_keycode=8, max_keycode=7 + len(rows))
        self.display = types.SimpleNamespace(info=info)

    def get_keyboard_mapping(self, first, count):
        return [tuple(row) for row in self.rows[first - 8:first - 8 + count]]

    def change_keyboard_mapping(self, first, keysyms):
        self.changes.append((first, keysyms))
        self.rows[first - 8] = list(keysyms[0])

    def sync(self):
        """Nothing is queued here."""


@pytest.fixture
def clock(monkeypatch):
    now = types.SimpleNamespace(value=100.0, slept=[])

    def sleep(seconds):
        now.slept.append(seconds)
        now.value += seconds
    monkeypatch.setattr(x11_spare_keys, "time", types.SimpleNamespace(monotonic=lambda: now.value, sleep=sleep))
    monkeypatch.setattr(x11_spare_keys, "atexit", types.SimpleNamespace(register=lambda _call: None))
    return now


@pytest.fixture
def display(clock):
    # 8 and 10 are empty; 9 has a character on its shifted level only.
    return _Display([(0, 0), (0, 0x41), (0, 0), (0x61, 0x41)])


def test_an_empty_key_is_lent_and_kept_for_the_next_time(display):
    keys = SpareKeys()
    assert keys.key_for(display, _ZHONG) == 10
    assert keys.key_for(display, _ZHONG) == 10
    assert display.changes == [(10, [(0x01004E2D, 0x01004E2D)])]


def test_a_key_in_use_on_any_level_is_never_lent(display):
    keys = SpareKeys()
    assert {keys.key_for(display, character) for character in (_ZHONG, _WEN, _ZI)} == {8, 10}
    assert display.rows[1] == [0, 0x41]


def test_the_longest_unused_key_is_lent_again_after_its_reader_had_time(display, clock):
    keys = SpareKeys()
    keys.key_for(display, _ZHONG)
    keys.key_for(display, _WEN)
    keys.key_for(display, _ZHONG)
    assert keys.key_for(display, _ZI) == 8  # 文 had it
    assert clock.slept == [pytest.approx(0.1)]


def test_a_keymap_loaded_meanwhile_is_noticed(display):
    keys = SpareKeys()
    keys.key_for(display, _ZHONG)
    display.rows[2] = [0x62, 0x42]
    assert keys.key_for(display, _ZHONG) == 8


def test_no_spare_key_means_no_answer(clock):
    assert SpareKeys().key_for(_Display([(0x61, 0x41)]), _ZHONG) is None


def test_release_empties_only_what_is_still_lent(display):
    keys = SpareKeys()
    keys.key_for(display, _ZHONG)
    keys.key_for(display, _WEN)
    display.rows[2] = [0x62, 0x42]  # another program took 中's key
    keys.release()
    assert display.rows[0] == [0, 0]
    assert display.rows[2] == [0x62, 0x42]


def test_release_survives_a_display_that_is_gone(display, monkeypatch):
    keys = SpareKeys()
    keys.key_for(display, _ZHONG)

    def closed(*_args):
        raise OSError("display closed")
    monkeypatch.setattr(display, "get_keyboard_mapping", closed)
    keys.release()
