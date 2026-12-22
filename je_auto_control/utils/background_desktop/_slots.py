"""How many background desktops may be open on this machine at once, counted across processes.

A session costs whatever its program costs, and managed tasks each open theirs in a process of their own,
so a limit per process bounds nothing. A session holds one of a fixed number of small lock files instead;
the system lets go of a lock when its process ends, however it ends, so a crash leaves nothing taken.
"""
import os
from pathlib import Path
from typing import Any, List, Optional

from je_auto_control.utils.background_desktop.errors import BackgroundDesktopBusy, BackgroundDesktopError
from je_auto_control.utils.json_store.json_store import _try_os_lock
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: How many may be open on the machine unless ``LIMIT_VARIABLE`` says otherwise, and the most it may say.
DEFAULT_LIMIT = 16
MAX_LIMIT = 64
LIMIT_VARIABLE = "JE_AUTOCONTROL_BACKGROUND_DESKTOPS"


def machine_limit() -> int:
    """How many background desktops may be open on this machine at once."""
    raw = os.environ.get(LIMIT_VARIABLE, "").strip()
    if not raw:
        return DEFAULT_LIMIT
    if not raw.isdigit() or not 1 <= int(raw) <= MAX_LIMIT:
        raise BackgroundDesktopError(f"{LIMIT_VARIABLE} is a number from 1 to {MAX_LIMIT}, not {raw!r}")
    return int(raw)


def _folder() -> Path:
    return Path.home() / ".je_auto_control" / "background_desktops"


class MachineSlot:
    """One of the machine's places for a background desktop, held until :meth:`release`."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def release(self) -> None:
        """Give the place back; safe to call twice."""
        if self._stream is not None:
            self._stream.close()                # closing the file lets go of its lock
            self._stream = None


def take_slot() -> Optional[MachineSlot]:
    """Take a free place, or ``None`` when every one is held.

    A folder that cannot be written to counts nothing: the session opens, and the log says why.
    """
    folder, limit = _folder(), machine_limit()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for number in range(limit):
            stream = (folder / f"slot-{number}.lock").open("a+b")
            if _try_os_lock(stream.fileno()):
                return MachineSlot(stream)
            stream.close()
    except OSError as error:
        autocontrol_logger.warning("background desktops are not counted on this machine: %r", error)
        return MachineSlot(None)
    return None


def slot_free() -> bool:
    """Whether a desktop could be opened now; another process may take the place meanwhile."""
    slot = take_slot()
    if slot is None:
        return False
    slot.release()
    return True


def require_slot() -> MachineSlot:
    """Take a free place, or raise saying how to allow more."""
    slot = take_slot()
    if slot is None:
        raise BackgroundDesktopBusy(f"{machine_limit()} background desktops are open on this machine already; "
                                    f"close one first, or allow more with {LIMIT_VARIABLE}")
    return slot


__all__: List[str] = ["DEFAULT_LIMIT", "LIMIT_VARIABLE", "MachineSlot", "machine_limit", "require_slot", "slot_free",
                      "take_slot"]
