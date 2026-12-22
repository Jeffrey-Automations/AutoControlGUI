"""X11 recorder: what the RECORD extension reports, shaped into the recorder surface.

Everything after the capture is shared with Windows and macOS and lives in
:mod:`je_auto_control.utils.input_macro.recorder_base`. This backend used to
have its own copy, which kept key releases and nothing else: a drag, a key held
with another one, the wheel and the time between events were all lost, and
keys that overlapped came out in the order they were let go.
"""
from queue import Queue
from typing import Any, Dict, List, Optional

from je_auto_control.utils.exception.exception_tags import linux_import_error_message
from je_auto_control.utils.exception.exceptions import AutoControlException, AutoControlRecordException
from je_auto_control.utils.input_macro.recorder_base import InputRecorder
from je_auto_control.utils.platform_id import is_x11_unix

# === 平台檢查 Platform Check ===
# 僅允許在 Linux 環境執行，否則拋出例外
# Not "is this Linux" but "is this an X11 unix": a FreeBSD, OpenBSD or
# NetBSD desktop runs the same X server and the same python-Xlib, and
# nothing below is Linux-specific.
if not is_x11_unix():
    raise AutoControlException(linux_import_error_message)

from Xlib import X

from je_auto_control.linux_with_x11.listener.x11_linux_listener import (
    RawEvent, x11_linux_is_recording, x11_linux_record, x11_linux_stop_record, x11_linux_wait_until_observing,
)

#: How long the server may take to start reporting before recording counts as failed.
_START_SECONDS = 3.0
_KEY_OPERATIONS = {X.KeyPress: "key_down", X.KeyRelease: "key_up"}
_BUTTON_OPERATIONS = {X.ButtonPress: "mouse_down", X.ButtonRelease: "mouse_up"}
_BUTTON_NAMES = {1: "left", 2: "middle", 3: "right", 8: "x1", 9: "x2"}
#: X11 has no wheel event: a notch is a press and a release of button 4 (up) or 5 (down).
_WHEEL_NOTCH = {4: 1, 5: -1}


def _as_event(raw: RawEvent) -> Optional[Dict[str, Any]]:
    """One raw event as the recorders describe it; ``None`` for what a replay cannot repeat."""
    kind, detail, x, y, milliseconds = raw
    moment = milliseconds / 1000
    if kind in _KEY_OPERATIONS:
        return {"op": _KEY_OPERATIONS[kind], "vk": detail, "time": moment}
    if detail in _WHEEL_NOTCH:
        if kind == X.ButtonRelease:
            return None
        return {"op": "scroll", "delta": _WHEEL_NOTCH[detail], "x": x, "y": y, "time": moment}
    if detail not in _BUTTON_NAMES:
        return None
    return {"op": _BUTTON_OPERATIONS[kind], "button": _BUTTON_NAMES[detail], "x": x, "y": y, "time": moment}


class X11InputCapture:
    """One recording taken from the shared listener, with releases, the wheel and the server's times."""

    def __init__(self) -> None:
        self._queue: Queue[RawEvent] = Queue()

    @property
    def is_recording(self) -> bool:
        """Report the listener's cached state; this neither starts nor asks it."""
        return x11_linux_is_recording()

    def start(self) -> None:
        """Record from now on. Raises when the X server does not report input."""
        x11_linux_record(self._queue)
        if not x11_linux_wait_until_observing(_START_SECONDS):
            x11_linux_stop_record()
            raise AutoControlRecordException("the X server does not report input through its RECORD extension")

    def stop(self) -> List[Dict[str, Any]]:
        """Stop recording and return the events in the order they happened."""
        x11_linux_stop_record()
        recorded = list(self._queue.queue)      # a copy: the listener's last callback may still add to it
        events = (_as_event(raw) for raw in recorded)
        return [event for event in events if event is not None]


class X11LinuxRecorder(InputRecorder):
    """
    X11 Linux Recorder
    X11 錄製控制器
    - 可同時錄製滑鼠與鍵盤事件，也可只錄其中一種
    """

    @property
    def is_recording(self) -> bool:
        """Report cached listener capture state; this does not test native health."""
        return x11_linux_is_recording()

    def new_hook(self) -> X11InputCapture:
        """Return a fresh recording that has not started."""
        return X11InputCapture()


# === 全域 Recorder 實例 Global Recorder Instance ===
x11_linux_recorder = X11LinuxRecorder()
