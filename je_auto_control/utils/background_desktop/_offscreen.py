"""Off-screen mode: a job's windows live on the user's desktop, parked past the screens' edge, out of the way.

A desktop the user is not looking at is never composed, so a window that draws
through the GPU (Qt, Chromium, games) leaves no picture there. On the user's
own desktop it does, and ``PrintWindow`` reads it whole even where no screen
shows it. This module keeps such windows from being seen or felt:

* **Parked.** Programs start minimized without activation (Windows applies
  ``SW_SHOWMINNOACTIVE`` to a new process's first shown window), and each
  minimized window is restored straight to a place past the right edge of the
  virtual screen, so it is never drawn on a screen. A window-event hook moves
  any window of the job's processes that is created on, or moves onto, a
  screen; a sweep every :data:`SWEEP_MS` catches one no event announced.
* **No focus.** When one of them takes the foreground (a new process may), the
  foreground is handed back to the window the user had, and checked again for
  :data:`RECLAIM_S`: an activation still finishing on the program's busy thread
  can take it once more.
* **No taskbar button.** Each is taken off the taskbar as it is shown.
* **The screen stays on.** Windows composes nothing while the display is off
  or the session is locked, and a GPU-drawn window then captures blank; while
  this mode is open the display is kept from turning off (it cannot be woken
  once it is off).

The hook needs a message loop and must never wait for a program: it runs on a
thread of its own, moves windows with ``SWP_ASYNCWINDOWPOS`` (a synchronous
move of a busy program's window held every event up some 300 ms), and leaves
restoring a window, which waits for the program, to a second thread.
"""
import ctypes
import queue
import sys
import threading
import time
from ctypes import wintypes
from typing import Any, Dict, List, Optional, Set

from je_auto_control.utils.background_desktop import _jobs, _win32
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

if sys.platform != "win32":
    raise ImportError("background desktops need Windows")

#: How far past the right edge of the screens windows are parked.
PARK_MARGIN = 200
_START_TIMEOUT_S = 5.0
_PID_CACHE_LIMIT = 4096
_CLSID_TASKBAR_LIST = "{56FDF344-FD6D-11D0-958A-006097C9A090}"
_IID_TASKBAR_LIST = "{56FDF342-FD6D-11D0-958A-006097C9A090}"
_TASKBAR_HR_INIT, _TASKBAR_DELETE_TAB = 3, 5        # vtable slots after IUnknown
_PER_MONITOR_AWARE_V2 = -4
_ES_CONTINUOUS, _ES_DISPLAY_REQUIRED = 0x80000000, 0x00000002
_NO_REGION = 0                                       # GetWindowRgn's ERROR: the window has none
#: How often the job's windows are checked for one that came onto a screen unannounced.
SWEEP_MS = 200
#: How long, and how often, the foreground is checked after one of the job's windows took it.
RECLAIM_S = 2.0
RECLAIM_MS = 25
#: How long a window still on its way from minimized to its parked place is left out of the listed ones.
SETTLE_S = 5.0
_WM_WATCH = 0x8000 + 0x42                            # WM_APP + n: a thread message for the parker


def park_point() -> wintypes.POINT:
    """Where parked windows go: just past the right edge of every screen, near the top."""
    metrics = _win32.api().user32.GetSystemMetrics
    right = metrics(_win32.SM_XVIRTUALSCREEN) + metrics(_win32.SM_CXVIRTUALSCREEN)
    return wintypes.POINT(right + PARK_MARGIN, metrics(_win32.SM_YVIRTUALSCREEN) + PARK_MARGIN // 4)


def restore_parked(hwnd: int) -> None:
    """Restore a minimized window, without activating it, to the parking place at its normal size.

    ``SetWindowPlacement`` pulls a restored window onto a monitor, so it lands just inside the screens'
    edge before it can be moved out: for that moment the window has an empty region and draws nothing
    there. Its own region, if it had one, is put back once it is parked. Every call here waits for the
    program's thread, which is why this runs on the mover thread and never on the hook's.
    """
    api = _win32.api()
    user32, gdi32 = api.user32, api.gdi32
    placement = _win32.WindowPlacement()
    placement.length = ctypes.sizeof(placement)
    if not user32.GetWindowPlacement(hwnd, ctypes.byref(placement)):
        return
    own_region = gdi32.CreateRectRgn(0, 0, 0, 0)
    if user32.GetWindowRgn(hwnd, own_region) == _NO_REGION:
        gdi32.DeleteObject(own_region)
        own_region = None
    user32.SetWindowRgn(hwnd, gdi32.CreateRectRgn(0, 0, 0, 0), False)     # the system owns it from here
    normal = placement.rcNormalPosition
    width, height = normal.right - normal.left, normal.bottom - normal.top
    point = park_point()
    placement.rcNormalPosition = wintypes.RECT(point.x, point.y, point.x + width, point.y + height)
    placement.showCmd = _win32.SW_SHOWNOACTIVATE
    try:
        user32.SetWindowPlacement(hwnd, ctypes.byref(placement))
        user32.SetWindowPos(hwnd, None, point.x, point.y, 0, 0, _win32.SWP_PARK & ~_win32.SWP_ASYNCWINDOWPOS)
    finally:
        user32.SetWindowRgn(hwnd, own_region, True)


def _on_a_screen(rect: wintypes.RECT) -> bool:
    metrics = _win32.api().user32.GetSystemMetrics
    left, top = metrics(_win32.SM_XVIRTUALSCREEN), metrics(_win32.SM_YVIRTUALSCREEN)
    right, bottom = left + metrics(_win32.SM_CXVIRTUALSCREEN), top + metrics(_win32.SM_CYVIRTUALSCREEN)
    return rect.right > left and rect.left < right and rect.bottom > top and rect.top < bottom


def _shown_to_the_user(hwnd: int) -> bool:
    """Whether some part of a window lies on a screen: a parked one, whoever parked it, does not."""
    rect = wintypes.RECT()
    return bool(_win32.api().user32.GetWindowRect(hwnd, ctypes.byref(rect))) and _on_a_screen(rect)


class _TaskbarList:
    """``ITaskbarList`` through its vtable: enough to take a window's button off the taskbar."""

    def __init__(self) -> None:
        self._pointer = ctypes.c_void_p()
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitializeEx(None, 2)                    # apartment-threaded, on the parker's thread
        clsid, iid = (ctypes.c_byte * 16)(), (ctypes.c_byte * 16)()
        ole32.CLSIDFromString(_CLSID_TASKBAR_LIST, ctypes.byref(clsid))
        ole32.CLSIDFromString(_IID_TASKBAR_LIST, ctypes.byref(iid))
        if ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(self._pointer)):
            self._pointer = ctypes.c_void_p()
            return
        self._call(_TASKBAR_HR_INIT)

    def _call(self, slot: int, *args: Any) -> int:
        vtable = ctypes.cast(ctypes.cast(self._pointer, ctypes.POINTER(ctypes.c_void_p))[0],
                             ctypes.POINTER(ctypes.c_void_p))
        prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *[wintypes.HWND] * len(args))
        return int(prototype(vtable[slot])(self._pointer, *args))

    def remove(self, hwnd: int) -> None:
        """Take a window's button off the taskbar (nothing if the taskbar could not be reached)."""
        if self._pointer:
            self._call(_TASKBAR_DELETE_TAB, hwnd)


#: Every parker working in this process: no window of any of their programs is ever the user's.
_open_parkers: List["WindowParker"] = []
_open_lock = threading.Lock()


class WindowParker:
    """Keep every top-level window of a job's processes parked, unfocused and off the taskbar."""

    def __init__(self, job: Any) -> None:
        """Start watching; returns once the hook is in place."""
        self._job = job
        self._members: Dict[int, bool] = {}
        self._user_foreground: Optional[int] = None
        self._thread_id = 0
        self._watching: Dict[int, threading.Event] = {}
        self._hooks: List[Any] = []
        self._taskbar: Optional[_TaskbarList] = None
        self.display: Any = None
        self._restored: Set[int] = set()
        self._restoring: Dict[int, float] = {}               # until when each one is waited for
        self._restores: "queue.Queue[Optional[int]]" = queue.Queue()
        self._reclaim_until = 0.0
        self._sweep_timer = self._reclaim_timer = 0
        self.parked = 0
        self.focus_returned = 0
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="background-desktop-parker", daemon=True)
        self._thread.start()
        if not self._ready.wait(_START_TIMEOUT_S) or not self._thread_id:
            raise BackgroundDesktopError("the window parker did not start")
        self._mover = threading.Thread(target=self._restore_loop, name="background-desktop-mover", daemon=True)
        self._mover.start()
        with _open_lock:
            _open_parkers.append(self)

    def forget_processes(self) -> None:
        """Drop the cached answers to "is this process in the job" (a new launch may reuse a pid)."""
        self._members.clear()

    def is_member(self, pid: int) -> bool:
        """Whether a process belongs to the job (cached)."""
        known = self._members.get(pid)
        if known is not None:
            return known
        api = _win32.api()
        member = wintypes.BOOL(False)
        handle = api.kernel32.OpenProcess(_win32.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            api.kernel32.IsProcessInJob(handle, self._job, ctypes.byref(member))
            api.kernel32.CloseHandle(handle)
        if len(self._members) > _PID_CACHE_LIMIT:
            self._members.clear()
        self._members[pid] = bool(member.value)
        return bool(member.value)

    def _pid_of(self, hwnd: int) -> int:
        pid = wintypes.DWORD()
        _win32.api().user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)

    def _run(self) -> None:
        api = _win32.api()
        # Physical pixels on this thread whatever the process chose, so the screens' edge and the parking
        # place are measured in the same units as every window's rectangle.
        api.user32.SetThreadDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
        self._thread_id = int(api.kernel32.GetCurrentThreadId())
        api.kernel32.SetThreadExecutionState(_ES_CONTINUOUS | _ES_DISPLAY_REQUIRED)    # held while this thread runs
        self._taskbar = _TaskbarList()
        from je_auto_control.utils.background_desktop._screen import DisplayWatcher
        self.display = DisplayWatcher()
        foreground = api.user32.GetForegroundWindow()
        self._user_foreground = foreground if foreground and self._is_the_users(foreground) else None
        self._callback = _win32.WINEVENTPROC(self._on_event)
        # System-wide only what is rare (a window made or shown, the foreground moving); everything a
        # launched process does, its moves included, through a hook on that process alone. A hook on every
        # location change in the system fell some 300 ms behind while the user moved the mouse.
        self._hooks = [self._hook(_win32.EVENT_SYSTEM_FOREGROUND, _win32.EVENT_SYSTEM_FOREGROUND, 0),
                       self._hook(_win32.EVENT_OBJECT_CREATE, _win32.EVENT_OBJECT_SHOW, 0)]
        self._sweep_timer = api.user32.SetTimer(None, 0, SWEEP_MS, None)
        self._ready.set()
        message = wintypes.MSG()
        try:
            while api.user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                try:
                    self._on_message(message)
                except Exception as error:  # noqa: BLE001  # reason: logged; the parker must outlive one bad message
                    autocontrol_logger.warning("window parker could not handle a message: %r", error)
        finally:
            api.kernel32.SetThreadExecutionState(_ES_CONTINUOUS)
            if self.display is not None:
                self.display.close()
            api.user32.KillTimer(None, self._sweep_timer)
            if self._reclaim_timer:
                api.user32.KillTimer(None, self._reclaim_timer)
            for hook in self._hooks:
                api.user32.UnhookWinEvent(hook)

    def _hook(self, low: int, high: int, pid: int) -> Any:
        flags = _win32.WINEVENT_OUTOFCONTEXT | _win32.WINEVENT_SKIPOWNPROCESS
        return _win32.api().user32.SetWinEventHook(low, high, None, self._callback, pid, 0, flags)

    def _on_message(self, message: wintypes.MSG) -> None:
        if message.hWnd:
            _win32.api().user32.DispatchMessageW(ctypes.byref(message))
        elif message.message == _win32.WM_TIMER and message.wParam == self._reclaim_timer:
            self._reclaim()
        elif message.message == _win32.WM_TIMER:
            self.sweep()
        elif message.message == _WM_WATCH:
            pid = int(message.wParam)
            self._hooks.append(self._hook(_win32.EVENT_OBJECT_CREATE, _win32.EVENT_OBJECT_LOCATIONCHANGE, pid))
            watched = self._watching.pop(pid, None)
            if watched is not None:
                watched.set()

    def watch(self, pid: int) -> None:
        """Follow everything a newly launched process does with its windows; returns once the hook is in place."""
        done = threading.Event()
        self._watching[pid] = done
        self.forget_processes()
        _win32.api().user32.PostThreadMessageW(self._thread_id, _WM_WATCH, pid, 0)
        done.wait(_START_TIMEOUT_S)

    def sweep(self) -> None:
        """Park any of the job's windows that came onto a screen without an event saying so (a child's)."""
        for hwnd in self.windows():
            self._keep_away(hwnd, 0)

    def _on_event(self, _hook: Any, event: int, hwnd: Optional[int], id_object: int, _child: int,
                  _thread: int, _time: int) -> None:
        if not hwnd:
            return
        try:
            if event == _win32.EVENT_SYSTEM_FOREGROUND:
                self._on_foreground(hwnd)
            elif id_object == _win32.OBJID_WINDOW and self.is_member(self._pid_of(hwnd)):
                self._keep_away(hwnd, event)
        except OSError as error:      # a window that closed under the hook; the next event still comes
            autocontrol_logger.debug("window parker skipped an event: %r", error)

    def _is_the_users(self, hwnd: int) -> bool:
        """Whether the foreground may be given back to a window: it shows on a screen and belongs to no session.

        Another session's window is one of its programs': asked of every parker of this process and, for a
        session of another process, of its job. Where the window lies does not tell: it can take the
        foreground before its own session has parked it.
        """
        pid = self._pid_of(hwnd)
        with _open_lock:                       # a parker leaves the list before its job is closed
            if any(parker.is_member(pid) for parker in _open_parkers):
                return False
        return _shown_to_the_user(hwnd) and not _jobs.in_a_session(pid)

    def _on_foreground(self, hwnd: int) -> None:
        if not self.is_member(self._pid_of(hwnd)):
            if self._is_the_users(hwnd):
                self._user_foreground = hwnd
            return
        self._give_back(hwnd)
        self._reclaim_until = time.monotonic() + RECLAIM_S
        if not self._reclaim_timer:
            self._reclaim_timer = _win32.api().user32.SetTimer(None, 0, RECLAIM_MS, None)

    def _reclaim(self) -> None:
        """While :data:`RECLAIM_S` lasts, take the foreground back each time one of the job's windows has it."""
        user32 = _win32.api().user32
        if time.monotonic() > self._reclaim_until:
            user32.KillTimer(None, self._reclaim_timer)
            self._reclaim_timer = 0
            return
        foreground = user32.GetForegroundWindow()
        if foreground and self.is_member(self._pid_of(foreground)):
            self._give_back(foreground)

    def _give_back(self, taken_by: int) -> None:
        """Hand the foreground to the user's window.

        Windows lets a process set the foreground once and refuses it from then on, joined to the holder's
        input or not. Raising the window first, while joined, makes it work every time; measured, that took
        some 5 ms and waited neither for a program that hung nor for a user's window that did.
        """
        user32 = _win32.api().user32
        target = self._user_foreground
        if not target or not user32.IsWindow(target):
            return
        theirs = user32.GetWindowThreadProcessId(taken_by, None)
        user32.AttachThreadInput(self._thread_id, theirs, True)
        try:
            user32.BringWindowToTop(target)
            if user32.SetForegroundWindow(target):
                self.focus_returned += 1
        finally:
            user32.AttachThreadInput(self._thread_id, theirs, False)

    def _restore_loop(self) -> None:
        """Restore each first-minimized window straight to its parked place (waits for its program)."""
        _win32.api().user32.SetThreadDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
        while True:
            hwnd = self._restores.get()
            if hwnd is None:
                return
            try:
                restore_parked(hwnd)
            except OSError as error:
                autocontrol_logger.debug("could not restore a parked window: %r", error)
            finally:
                self._restoring.pop(hwnd, None)

    def _keep_away(self, hwnd: int, event: int) -> None:
        user32 = _win32.api().user32
        if user32.GetWindowLongPtrW(hwnd, _win32.GWL_STYLE) & _win32.WS_CHILD:
            return
        if user32.IsIconic(hwnd):
            if hwnd not in self._restored and user32.IsWindowVisible(hwnd):
                self._restoring[hwnd] = time.monotonic() + SETTLE_S
                self._restored.add(hwnd)
                self._restores.put(hwnd)
            return
        rect = wintypes.RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)) and _on_a_screen(rect):
            point = park_point()
            user32.SetWindowPos(hwnd, None, point.x, point.y, 0, 0, _win32.SWP_PARK)
            self.parked += 1
        if event == _win32.EVENT_OBJECT_SHOW and self._taskbar is not None:
            self._taskbar.remove(hwnd)

    def windows(self) -> List[int]:
        """Every top-level window of the job's processes, front to back."""
        found: List[int] = []

        def collect(hwnd: int, _param: int) -> bool:
            if self.is_member(self._pid_of(hwnd)):
                found.append(hwnd)
            return True

        _win32.api().user32.EnumWindows(_win32.WNDENUMPROC(collect), 0)
        return found

    def settled_windows(self) -> List[int]:
        """:meth:`windows` without those still on their way from minimized to their parked place.

        Until it is restored a program's first window has the size of a minimized one, and a point worked out
        from that size is another place of the real window. One whose program does not answer within
        :data:`SETTLE_S`, and one the program minimized later, is listed as it is.
        """
        return [hwnd for hwnd in self.windows() if self._settled(hwnd)]

    def _settled(self, hwnd: int) -> bool:
        if hwnd not in self._restored:
            return not _win32.api().user32.IsIconic(hwnd)
        return time.monotonic() > self._restoring.get(hwnd, 0.0)

    def stop(self) -> None:
        """Remove the hooks and end the threads."""
        with _open_lock:
            if self in _open_parkers:
                _open_parkers.remove(self)
        self._restores.put(None)
        if self._thread_id:
            _win32.api().user32.PostThreadMessageW(self._thread_id, _win32.WM_QUIT, 0, 0)
        self._thread.join(_START_TIMEOUT_S)
