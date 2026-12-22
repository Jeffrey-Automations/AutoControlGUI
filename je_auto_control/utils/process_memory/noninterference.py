"""Whether background work disturbed the person at the desktop, told apart from what that person did.

The foreground window, the cursor and the time of the last input are read before, during and after an
operation. A change alone says nothing: someone using the computer changes all three all the time.
The verdict is about this work instead:

* ``undisturbed``: nothing changed;
* ``user_active``: something changed, but a window of this work's programs was never in the foreground
  and the work sent no real input, so the change was not its doing;
* ``disturbed``: one of its programs was in the foreground, or it sent real input;
* ``not_verified``: there was nothing to compare.

Windows does not say who sent an input event, so the work has to say for itself whether it called a
function that sends one (``sent_input``). What runs on a hidden desktop never does, which
``test_background_desktop_no_real_input.py`` holds the code to.
"""
from __future__ import annotations

import ctypes
import sys
import threading
from dataclasses import dataclass
from typing import Callable, Sequence

from .models import FailureReason, MemoryObservationError

UNDISTURBED, USER_ACTIVE, DISTURBED, NOT_VERIFIED = "undisturbed", "user_active", "disturbed", "not_verified"


@dataclass(frozen=True)
class DesktopSample:
    """Single read-only desktop witness reading; never activates windows or injects input."""

    foreground_hwnd: int
    foreground_pid: int
    cursor_x: int
    cursor_y: int
    last_input_tick: int


@dataclass(frozen=True)
class NoninterferenceEvidence:
    """What was seen of the active desktop while background work ran, and whether that work disturbed it."""

    status: str
    foreground_unchanged: bool | None = None
    cursor_unchanged: bool | None = None
    input_idle_unchanged: bool | None = None
    owned_foreground_stolen: bool | None = None
    samples: int = 0
    detail: str = ""
    sent_input: bool | None = None

    @property
    def disturbed(self) -> bool:
        """Whether this work disturbed the desktop; the user's own activity does not count."""
        return self.status == DISTURBED


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("dwTime", ctypes.c_uint32)]


def native_desktop_sample() -> DesktopSample:
    """Read foreground HWND/PID, cursor position, and last-input tick without disturbing desktop."""
    if sys.platform != "win32":
        raise MemoryObservationError(FailureReason.UNSUPPORTED)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    user32.GetWindowThreadProcessId.restype = ctypes.c_uint32
    user32.GetCursorPos.argtypes = [ctypes.POINTER(_Point)]
    user32.GetCursorPos.restype = ctypes.c_int
    user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LastInputInfo)]
    user32.GetLastInputInfo.restype = ctypes.c_int

    hwnd = int(user32.GetForegroundWindow() or 0)
    pid = ctypes.c_uint32(0)
    if hwnd:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    point = _Point()
    cursor_ok = bool(user32.GetCursorPos(ctypes.byref(point)))
    last_input = _LastInputInfo(cbSize=ctypes.sizeof(_LastInputInfo))
    input_ok = bool(user32.GetLastInputInfo(ctypes.byref(last_input)))
    if not cursor_ok or not input_ok:
        raise MemoryObservationError(FailureReason.UNREADABLE_REGION)
    return DesktopSample(hwnd, int(pid.value), int(point.x), int(point.y), int(last_input.dwTime))


class DesktopNoninterferenceMonitor:
    """Compare read-only desktop state before and after background work."""

    def __init__(self, *, probe: Callable[[], DesktopSample] | None = None,
                 enabled: bool = True) -> None:
        self._probe = probe
        self._enabled = enabled

    def sample(self) -> DesktopSample | None:
        """Capture one desktop sample, or None when unavailable/disabled."""
        if not self._enabled:
            return None
        if self._probe is not None:
            return self._probe()
        if sys.platform != "win32":
            return None
        return native_desktop_sample()

    def evaluate(self, before: DesktopSample | None, after: DesktopSample | None,
                 *, owned_pids: tuple[int, ...] = (), sent_input: bool = False) -> NoninterferenceEvidence:
        """Judge two samples; ``sent_input`` says whether the work called a function that sends real input."""
        if before is None or after is None:
            return NoninterferenceEvidence(status=NOT_VERIFIED, samples=0, detail="monitor_unavailable")
        return self.evaluate_series((before, after), owned_pids=owned_pids, sent_input=sent_input)

    def evaluate_series(self, samples: Sequence[DesktopSample], *, owned_pids: tuple[int, ...] = (),
                        sent_input: bool = False) -> NoninterferenceEvidence:
        """Judge every intermediate sample, so that a transient mid-operation theft of the foreground is caught."""
        if len(samples) < 2:
            return NoninterferenceEvidence(status=NOT_VERIFIED, samples=len(samples), detail="monitor_unavailable",
                                           sent_input=sent_input)
        stolen = _any_owned_foreground(samples, owned_pids)
        foreground_same, cursor_same, input_same = _series_unchanged(samples)
        status, detail = _verdict(stolen, sent_input, foreground_same, cursor_same, input_same)
        return NoninterferenceEvidence(
            status=status,
            foreground_unchanged=foreground_same,
            cursor_unchanged=cursor_same,
            input_idle_unchanged=input_same,
            owned_foreground_stolen=stolen,
            samples=len(samples),
            detail=detail,
            sent_input=sent_input,
        )

    def watch(self, *, interval_s: float = 0.005, owned_pids: tuple[int, ...] = (),
              owns: Callable[[int], bool] | None = None,
              sent_input: Callable[[], bool] | None = None) -> ContinuousNoninterferenceWatcher:
        """Return a context manager that polls continuously during an operation.

        ``owns`` answers whether a process is one of this work's, for programs that start others while it
        runs; ``sent_input`` is asked at the end whether the work sent real input.
        """
        return ContinuousNoninterferenceWatcher(self, interval_s=interval_s, owned_pids=owned_pids, owns=owns,
                                                sent_input=sent_input)


def _any_owned_foreground(samples: Sequence[DesktopSample], owned_pids: tuple[int, ...]) -> bool:
    owned_set = {pid for pid in owned_pids if isinstance(pid, int) and pid > 0}
    return any(item.foreground_pid in owned_set for item in samples)


def _series_unchanged(samples: Sequence[DesktopSample]) -> tuple[bool, bool, bool]:
    base = samples[0]
    rest = samples[1:]
    fg_same = all((s.foreground_hwnd, s.foreground_pid) == (base.foreground_hwnd, base.foreground_pid) for s in rest)
    cur_same = all((s.cursor_x, s.cursor_y) == (base.cursor_x, base.cursor_y) for s in rest)
    inp_same = all(s.last_input_tick == base.last_input_tick for s in rest)
    return fg_same, cur_same, inp_same


def _verdict(stolen: bool, sent_input: bool, foreground_same: bool, cursor_same: bool,
             input_same: bool) -> tuple[str, str]:
    """The status, and the one fact that says most about it."""
    if stolen:
        return DISTURBED, "owned_process_in_foreground"
    if sent_input:
        return DISTURBED, "real_input_sent"
    if not foreground_same:
        return USER_ACTIVE, "foreground_changed"
    if not cursor_same:
        return USER_ACTIVE, "cursor_moved"
    if not input_same:
        return USER_ACTIVE, "input_tick_advanced"
    return UNDISTURBED, "undisturbed"


class ContinuousNoninterferenceWatcher:
    """Continuously sample desktop state in a daemon thread to catch transient disturbances."""

    def __init__(self, monitor: DesktopNoninterferenceMonitor, *,
                 interval_s: float = 0.005, owned_pids: tuple[int, ...] = (),
                 owns: Callable[[int], bool] | None = None,
                 sent_input: Callable[[], bool] | None = None) -> None:
        self._monitor = monitor
        self._interval = max(0.001, min(float(interval_s), 1.0))
        self._owned_pids = set(owned_pids)
        self._owns, self._sent_input = owns, sent_input
        self._asked: set[int] = set()
        self._samples: list[DesktopSample] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.evidence: NoninterferenceEvidence = NoninterferenceEvidence(status=NOT_VERIFIED)

    def _record(self) -> None:
        reading = self._monitor.sample()
        if reading is None:
            return
        with self._lock:
            self._samples.append(reading)
            pid = reading.foreground_pid
            if self._owns is not None and pid not in self._asked:     # asked now: it may have ended by the end
                self._asked.add(pid)
                if self._owns(pid):
                    self._owned_pids.add(pid)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self._record()

    def __enter__(self) -> ContinuousNoninterferenceWatcher:
        self._record()
        self._thread = threading.Thread(target=self._run, daemon=True, name="AutoControlNoninterference")
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._record()
        with self._lock:
            captured, owned = tuple(self._samples), tuple(self._owned_pids)
        self.evidence = self._monitor.evaluate_series(
            captured, owned_pids=owned, sent_input=self._sent_input is not None and bool(self._sent_input()))
