"""Audit round 3 regression for the Linux X11 hotkey grab (finding 12).

_grab_masked registers a hotkey under several lock-mask variants. If a later
variant fails it must roll back the ones that already succeeded, otherwise the
grab leaks (and _registered is never updated, so every poll re-grabs and spams
BadAccess).

The Xlib stub stands in for python-Xlib everywhere, so an installed one is not
mixed into the test: with the real ``Xlib.error`` the grab takes the path a
fake window without ``get_geometry`` cannot follow, and only Linux saw it.
"""
import types

import pytest

from headless import _xlib_stub
from je_auto_control.utils.hotkey.backends.linux_backend import LinuxHotkeyBackend

_BINDING = types.SimpleNamespace(combo="ctrl+a", binding_id="b1")


class _Root:
    """A window whose server refuses the ``refuse``-th grab, reported with the next reply as X does."""

    def __init__(self, refuse=0):
        self.grabbed, self.ungrabbed = [], []
        self._refuse, self._pending = refuse, None

    def grab_key(self, _keycode, mask, _owner_events, _pointer_mode, _key_mode, onerror=None):
        self.grabbed.append(mask)
        if len(self.grabbed) == self._refuse:
            self._pending = onerror

    def get_geometry(self):
        if self._pending is not None:
            onerror, self._pending = self._pending, None
            onerror(RuntimeError("BadAccess"), None)

    def ungrab_key(self, _keycode, mask):
        self.ungrabbed.append(mask)


@pytest.fixture(autouse=True)
def _xlib(monkeypatch):
    _xlib_stub.install(monkeypatch)


def test_grab_masked_rolls_back_on_partial_failure():
    root = _Root(refuse=3)                          # variants: 0, Mod2, Lock, Mod2|Lock
    assert LinuxHotkeyBackend._grab_masked(root, _BINDING, mask=0x04, keycode=38) is False
    assert root.grabbed == [0x04, 0x14, 0x06]       # base | {0, Mod2, Lock}
    # The two grabs that succeeded (extra masks 0 and Mod2) are rolled back.
    assert root.ungrabbed == [0x04, 0x14]


def test_grab_masked_returns_true_when_all_variants_succeed():
    root = _Root()
    assert LinuxHotkeyBackend._grab_masked(root, _BINDING, mask=0x04, keycode=38) is True
    assert root.grabbed == [0x04, 0x14, 0x06, 0x16]
    assert root.ungrabbed == []                     # nothing rolled back on full success
