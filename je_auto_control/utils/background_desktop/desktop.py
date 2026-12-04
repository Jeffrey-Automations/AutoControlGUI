"""A Windows desktop of its own where programs run, are seen and are driven without touching the user's.

``CreateDesktopW`` makes a second desktop in the interactive window station;
programs started on it (``STARTUPINFO.lpDesktop``) open their windows there,
where the user never sees them. Input is posted to those windows as messages
and pictures come from ``PrintWindow``, so the user's cursor, keyboard focus
and foreground window stay as they were while an agent tests an application.
Everything launched is held in a job object that kills it when the desktop is
closed, children included.

Limits, by how Windows works: a window that paints through its own GPU surface
(Qt, Chromium, games) captures blank here (read its controls instead); posted
key messages do not change the keyboard state, so a shortcut that asks whether
Ctrl is held does not see it; and a program that insists on the desktop the
user is looking at (``SendInput`` of its own, a screen capture) does not work.
"""
import ctypes
import os
import re
import subprocess  # nosec B404  # reason: list2cmdline only, to quote an argv list for CreateProcessW
import sys
import threading
import uuid
from typing import Any, Dict, List, Optional, Sequence

from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
#: Default bounds of a control read: how deep, and how many controls.
DEFAULT_MAX_DEPTH = 8
DEFAULT_MAX_NODES = 400


def background_desktop_support() -> Dict[str, Any]:
    """Whether background desktops work here, and why not when they do not."""
    if sys.platform == "win32":
        return {"available": True, "platform": sys.platform, "reason": ""}
    return {"available": False, "platform": sys.platform,
            "reason": "background desktops need Windows; on Linux run the application under Xvfb instead"}


def _clean_argv(argv: Sequence[Any]) -> List[str]:
    if isinstance(argv, (str, bytes)) or not argv:
        raise BackgroundDesktopError("argv must be a non-empty list of strings")
    cleaned = [str(part) for part in argv]
    if any("\x00" in part for part in cleaned):
        raise BackgroundDesktopError("argv must not contain NUL characters")
    return cleaned


def _clean_directory(working_directory: Optional[str]) -> Optional[str]:
    if working_directory is None or working_directory == "":
        return None
    resolved = os.path.realpath(os.fspath(working_directory))
    if not os.path.isdir(resolved):
        raise BackgroundDesktopError(f"working_directory does not exist: {resolved}")
    return resolved


class BackgroundDesktop:
    """One hidden desktop, the programs launched on it, and the thread that reaches its windows.

    Use it as a context manager, or call :meth:`close`; closing kills every
    program launched here and everything they started.
    """

    name: str
    _api: Any
    _handle: Any
    _job: Any
    _thread: Any
    _lock: threading.Lock
    _processes: Dict[int, Any]
    _closed: bool

    def __init__(self, name: Optional[str] = None) -> None:
        """Create the desktop (``name`` defaults to a fresh ``autocontrol-…`` name)."""
        if sys.platform != "win32":     # spelled out so type checkers skip the rest elsewhere
            raise BackgroundDesktopError(background_desktop_support()["reason"])
        from je_auto_control.utils.background_desktop import _win32
        from je_auto_control.utils.background_desktop._worker import DesktopThread
        self.name = name or f"autocontrol-{uuid.uuid4().hex[:12]}"
        if not _NAME_PATTERN.match(self.name):
            raise BackgroundDesktopError("a desktop name is 1-64 letters, digits, '-' or '_'")
        self._api = _win32.api()
        self._lock = threading.Lock()
        self._processes: Dict[int, Any] = {}
        self._closed = False
        self._handle = self._api.user32.CreateDesktopW(self.name, None, None, 0, _win32.GENERIC_ALL, None)
        if not self._handle:
            raise BackgroundDesktopError(f"CreateDesktopW failed (error {_win32.last_error()})")
        try:
            self._job = self._make_job()
            self._thread = DesktopThread(self._attach, self.name)
        except BaseException:
            self._release_handles()
            raise
        autocontrol_logger.info("background desktop %s opened", self.name)

    def _attach(self) -> Optional[str]:
        from je_auto_control.utils.background_desktop import _win32
        if self._api.user32.SetThreadDesktop(self._handle):
            return None
        return f"SetThreadDesktop failed (error {_win32.last_error()})"

    def _make_job(self) -> Any:
        from je_auto_control.utils.background_desktop import _win32
        job = self._api.kernel32.CreateJobObjectW(None, None)
        if not job:
            raise BackgroundDesktopError(f"CreateJobObjectW failed (error {_win32.last_error()})")
        limits = _win32.ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = _win32.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self._api.kernel32.SetInformationJobObject(job, _win32.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                                                          ctypes.byref(limits), ctypes.sizeof(limits)):
            self._api.kernel32.CloseHandle(job)
            raise BackgroundDesktopError(f"SetInformationJobObject failed (error {_win32.last_error()})")
        return job

    @property
    def closed(self) -> bool:
        """Whether :meth:`close` has run."""
        return self._closed

    def _check_open(self) -> None:
        if self._closed:
            raise BackgroundDesktopError(f"background desktop {self.name} is closed")

    def launch(self, argv: Sequence[Any], working_directory: Optional[str] = None) -> Dict[str, Any]:
        """Start a program on this desktop (an argv list, no shell); its windows open here. Returns its pid."""
        from je_auto_control.utils.background_desktop import _win32
        self._check_open()
        cleaned, cwd = _clean_argv(argv), _clean_directory(working_directory)
        startup = _win32.StartupInfo()
        startup.cb = ctypes.sizeof(startup)
        startup.lpDesktop = f"WinSta0\\{self.name}"
        info = _win32.ProcessInformation()
        command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cleaned))
        flags = _win32.CREATE_SUSPENDED | _win32.CREATE_NO_WINDOW
        kernel32 = self._api.kernel32
        if not kernel32.CreateProcessW(None, command_line, None, None, False, flags, None, cwd,
                                       ctypes.byref(startup), ctypes.byref(info)):
            raise BackgroundDesktopError(f"could not start {cleaned[0]!r} (error {_win32.last_error()})")
        try:
            if not kernel32.AssignProcessToJobObject(self._job, info.hProcess):
                kernel32.TerminateProcess(info.hProcess, 1)
                raise BackgroundDesktopError(f"could not hold {cleaned[0]!r} in the desktop's job "
                                             f"(error {_win32.last_error()})")
            kernel32.ResumeThread(info.hThread)
        finally:
            kernel32.CloseHandle(info.hThread)
        with self._lock:
            self._processes[int(info.dwProcessId)] = info.hProcess
        return {"pid": int(info.dwProcessId), "argv": cleaned, "desktop": self.name}

    def processes(self) -> List[Dict[str, Any]]:
        """The programs launched here: pid, whether it still runs, and its exit code once it has ended."""
        from ctypes import wintypes
        from je_auto_control.utils.background_desktop import _win32
        with self._lock:
            handles = dict(self._processes)
        listed = []
        for pid, handle in handles.items():
            code = wintypes.DWORD()
            self._api.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            running = code.value == _win32.STILL_ACTIVE
            listed.append({"pid": pid, "running": running, "exit_code": None if running else int(code.value)})
        return listed

    def windows(self) -> List[Dict[str, Any]]:
        """The visible windows on this desktop, front to back."""
        from je_auto_control.utils.background_desktop import _windows
        self._check_open()
        return self._thread.call(_windows.list_windows, self._handle)

    def _resolve(self, window: Any) -> int:
        from je_auto_control.utils.background_desktop import _windows
        return _windows.choose_window(self.windows(), window)

    def capture(self, window: Any = None) -> Any:
        """A :class:`~je_auto_control.utils.background_desktop._capture.DesktopCapture` of one window.

        ``window`` is a handle from :meth:`windows`, text its title contains, or
        ``None`` for the frontmost window.
        """
        from je_auto_control.utils.background_desktop._capture import capture_window
        return self._thread.call(capture_window, self._resolve(window))

    def click(self, window: Any, x: int, y: int, button: str = "left", double: bool = False) -> Dict[str, Any]:
        """Click at (``x``, ``y``) of the window's picture, as :meth:`capture` returns it."""
        from je_auto_control.utils.background_desktop import _windows
        return self._thread.call(_windows.click, self._resolve(window), int(x), int(y), str(button), bool(double))

    def type_text(self, window: Any, text: str) -> Dict[str, Any]:
        """Type text into the control that has the window's keyboard focus."""
        from je_auto_control.utils.background_desktop import _windows
        return self._thread.call(_windows.type_text, self._resolve(window), str(text))

    def press_key(self, window: Any, key: str) -> Dict[str, Any]:
        """Press one named key (``enter``, ``tab``, ``f5``, ``left`` …) in the window's focused control."""
        from je_auto_control.utils.background_desktop import _windows
        virtual_key = _virtual_key(key)
        return {**self._thread.call(_windows.press_key, self._resolve(window), virtual_key), "key": key}

    def controls(self, window: Any = None, max_depth: int = DEFAULT_MAX_DEPTH,
                 max_nodes: int = DEFAULT_MAX_NODES) -> List[Dict[str, Any]]:
        """The window's controls through UI Automation, with rectangles in its picture's coordinates."""
        from je_auto_control.utils.background_desktop import _controls, _windows
        hwnd = self._resolve(window)
        origin = self._thread.call(_windows.window_origin, hwnd)
        return self._thread.call(_controls.read_controls, hwnd, origin, int(max_depth), int(max_nodes))

    def close(self) -> Dict[str, Any]:
        """Kill everything launched here, stop the desktop's thread and close the desktop. Safe to call twice."""
        with self._lock:
            if self._closed:
                return {"desktop": self.name, "closed": True, "launched": 0}
            self._closed = True
            launched = len(self._processes)
        self._api.kernel32.TerminateJobObject(self._job, 1)
        self._thread.stop()
        self._release_handles()
        autocontrol_logger.info("background desktop %s closed", self.name)
        return {"desktop": self.name, "closed": True, "launched": launched}

    def _release_handles(self) -> None:
        kernel32 = self._api.kernel32
        with self._lock:
            handles, self._processes = list(self._processes.values()), {}
        for handle in handles:
            kernel32.CloseHandle(handle)
        job = getattr(self, "_job", None)
        if job:
            kernel32.CloseHandle(job)
            self._job = None
        if self._handle:
            self._api.user32.CloseDesktop(self._handle)
            self._handle = None

    def __enter__(self) -> "BackgroundDesktop":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()


def _virtual_key(key: str) -> int:
    """The Windows virtual-key code of a key name, by the same table the rest of the library types with."""
    from je_auto_control.wrapper.platform_wrapper import keyboard_keys_table
    name = str(key).strip().lower()
    try:
        return int(keyboard_keys_table[name])
    except KeyError:
        raise BackgroundDesktopError(f"unknown key {key!r}") from None
