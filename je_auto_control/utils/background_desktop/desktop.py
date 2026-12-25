"""A Windows desktop of its own where programs run, are seen and are driven without touching the user's.

``CreateDesktopW`` makes a second desktop in the interactive window station;
programs started on it (``STARTUPINFO.lpDesktop``) open their windows there,
where the user never sees them. Input is posted to those windows as messages
and pictures come from ``PrintWindow``, so the user's cursor, keyboard focus
and foreground window stay as they were while an agent tests an application.
Everything launched is held in a job object that kills it when the desktop is
closed, children included.

A desktop nobody looks at is never composed, so a window that paints through
its own GPU surface (Qt, Chromium, games) captures blank there. For those,
``mode="offscreen"`` runs the programs on the user's own desktop instead, where
their pictures exist, and keeps their windows parked past the screens' edge,
off the taskbar and out of the keyboard focus (see ``_offscreen``).

Limits, by how Windows works: posted key messages do not change the keyboard
state, so a shortcut that asks whether Ctrl is held does not see it; and a
program that insists on the desktop the user is looking at (``SendInput`` of
its own, a screen capture) does not work in the hidden mode.
"""
import ctypes
import os
import re
import shutil
import subprocess  # nosec B404  # reason: list2cmdline only, to quote an argv list for CreateProcessW
import sys
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from je_auto_control.utils.background_desktop import _venv
from je_auto_control.utils.background_desktop._slots import MachineSlot, require_slot
from je_auto_control.utils.background_desktop._wait import DEFAULT_WAIT_S, wait_for_window
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
#: Default bounds of a control read: how deep, and how many controls.
DEFAULT_MAX_DEPTH = 8
DEFAULT_MAX_NODES = 400
#: How long a program has to paste or copy once it is told to.
CLIPBOARD_WAIT_S = 5.0
#: ``hidden``: a desktop of its own (the user's desktop is never touched; GPU windows capture blank).
#: ``offscreen``: the user's desktop, windows parked past the screens' edge (GPU windows capture).
MODES = ("hidden", "offscreen")
_PER_MONITOR_AWARE_V2 = -4
_PROFILE_REMOVE_TRIES = 10
_FIRST_STATE_WAIT_S = 1.0
_PROFILE_REMOVE_WAIT_S = 0.2


def background_desktop_support() -> Dict[str, Any]:
    """Whether background desktops work here, and why not when they do not."""
    if sys.platform == "win32":
        return {"available": True, "platform": sys.platform, "reason": ""}
    if sys.platform == "linux":
        from je_auto_control.utils.background_desktop._xvfb import xvfb_support
        return xvfb_support()
    return {"available": False, "platform": sys.platform,
            "reason": "background desktops need Windows, or Linux with Xvfb"}


def _program_machine(program: str) -> int:
    """The machine a program's executable is built for (found as CreateProcessW would: a path, or on PATH)."""
    from je_auto_control.utils.background_desktop import _inject
    return _inject.image_machine(program if os.path.dirname(program) else shutil.which(program))


def _launch_environment(machine: int, extra: Mapping[str, str], unmodified: bool) -> Tuple[Any, bool]:
    """The environment block a launched program gets, ``extra`` in it, and whether it enables the Vulkan layer."""
    from je_auto_control.utils.background_desktop import _framehook, _vk_layer
    layered = _vk_layer.environment_for_launch(os.environ, _framehook.environment_allows() and not unmodified, machine)
    return _vk_layer.environment_block({**(layered or os.environ), **extra}), layered is not None


def _checked_name(name: Optional[str]) -> str:
    checked = name or f"autocontrol-{uuid.uuid4().hex[:12]}"
    if not _NAME_PATTERN.match(checked):
        raise BackgroundDesktopError("a desktop name is 1-64 letters, digits, '-' or '_'")
    return checked


def _checked_mode(mode: str) -> str:
    if mode not in MODES:
        raise BackgroundDesktopError(f"mode is one of {MODES}, not {mode!r}")
    return mode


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
    mode: str
    _api: Any
    _parker: Any
    _chromium: Any
    _inside: Any
    _held_layers: Dict[bool, int]
    _handle: Any
    _job: Any
    _thread: Any
    _lock: threading.Lock
    _processes: Dict[int, Any]
    _closed: bool
    _woke_display: bool
    _slot: MachineSlot
    _states: Any
    _controls_pages: Any
    _probes: Any = None

    def __new__(cls, *_args: Any, **_kwargs: Any) -> "BackgroundDesktop":
        """On Linux a session is an Xvfb display of its own (``XvfbDesktop``)."""
        if cls is BackgroundDesktop and sys.platform == "linux":
            from je_auto_control.utils.background_desktop._xvfb import XvfbDesktop
            return super().__new__(XvfbDesktop)
        return super().__new__(cls)

    def __init__(self, name: Optional[str] = None, mode: str = "hidden", wake_display: bool = False) -> None:
        """Create the desktop (``name`` defaults to a fresh ``autocontrol-…`` name; ``mode`` is one of
        :data:`MODES`).

        ``wake_display`` (off-screen only) turns the user's display back on if it is off, since nothing
        is composed, and GPU-drawn windows have no picture, while it is: the desktop is then on show.
        """
        if sys.platform != "win32":     # spelled out so type checkers skip the rest elsewhere
            raise BackgroundDesktopError(background_desktop_support()["reason"])
        from je_auto_control.utils.background_desktop import _win32
        self.name, self.mode = _checked_name(name), _checked_mode(mode)
        self._api = _win32.api()
        self._lock = threading.Lock()
        self._processes: Dict[int, Any] = {}
        self._profiles: List[str] = []
        from je_auto_control.utils.background_desktop._framehook import InsideFrames
        self._inside = InsideFrames(self._in_job)
        self._held_layers: Dict[bool, int] = {}
        from je_auto_control.utils.background_desktop._chromium import ChromiumRoutes
        self._chromium = ChromiumRoutes()
        self._closed = self._woke_display = False
        from je_auto_control.utils.background_desktop._states import ProgramStates
        self._states = ProgramStates(self._runs_here)
        from je_auto_control.utils.background_desktop._program_controls import ProgramControls
        self._controls_pages = ProgramControls(self._runs_here)
        from je_auto_control.utils.background_desktop._members import job_members
        from je_auto_control.utils.background_desktop._probes import ProgramProbes
        self._probes = ProgramProbes(self.name, lambda: job_members(self._job), self._inside.modified)
        from je_auto_control.utils.background_desktop._clipboard import ClipboardWatch
        self._clipboard: Any = ClipboardWatch(self._in_job)
        self._handle = self._parker = None
        self._slot = require_slot()
        try:
            self._open_place()
        except BaseException:
            self._slot.release()
            raise
        autocontrol_logger.info("background desktop %s opened (%s)", self.name, mode)
        if wake_display and self._parker is not None:
            self._wake_if_dark()

    def _open_place(self) -> None:
        """Hidden: create the desktop. Both: the job, the parker (off-screen) and the thread that works."""
        from je_auto_control.utils.background_desktop import _win32
        from je_auto_control.utils.background_desktop._jobs import make_job
        from je_auto_control.utils.background_desktop._worker import DesktopThread
        if self.mode == "hidden":
            self._handle = self._api.user32.CreateDesktopW(self.name, None, None, 0, _win32.GENERIC_ALL, None)
            if not self._handle:
                raise BackgroundDesktopError(f"CreateDesktopW failed (error {_win32.last_error()})")
        try:
            self._job = make_job()
            if self.mode == "offscreen":
                from je_auto_control.utils.background_desktop._offscreen import WindowParker
                self._parker = WindowParker(self._job)
            self._thread = DesktopThread(self._attach, self.name, self._chromium.close)
        except BaseException:
            if self._parker is not None:
                self._parker.stop()
            self._release_programs()
            self._release_place()
            raise

    def _attach(self) -> Optional[str]:
        from je_auto_control.utils.background_desktop import _win32
        # Physical pixels on this thread whatever the process chose: the picture, click coordinates and
        # UI Automation's rectangles (always physical) then share one unit.
        self._api.user32.SetThreadDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
        if self._handle is None or self._api.user32.SetThreadDesktop(self._handle):
            return None
        return f"SetThreadDesktop failed (error {_win32.last_error()})"

    @property
    def closed(self) -> bool:
        """Whether :meth:`close` has run."""
        return self._closed

    @property
    def status(self) -> str:
        """``ready``, ``busy`` with a call, ``stuck`` in one its caller gave up on, or ``closed``; never waits."""
        if self._closed:
            return "closed"
        if not self._thread.answering:
            return "stuck"
        return "busy" if self._thread.busy else "ready"

    def _check_open(self) -> None:
        if self._closed:
            raise BackgroundDesktopError(f"background desktop {self.name} is closed")

    def launch(self, argv: Sequence[Any], working_directory: Optional[str] = None,
               chromium: bool = False, electron: bool = False, unmodified: bool = False) -> Dict[str, Any]:
        """Start a program on this desktop (an argv list, no shell); its windows open here. Returns its pid.

        ``chromium`` is for a Chromium browser (Chrome, Edge), ``electron`` for an app built on Electron:
        either is then driven through DevTools (see ``_chromium``). ``unmodified`` loads no library into the
        program or what it starts, as a program probe requires; windows drawn by the GPU then capture blank
        on a hidden desktop.
        """
        self._check_open()
        cleaned, cwd = _clean_argv(argv), _clean_directory(working_directory)
        pages: List[str] = []
        if chromium and electron:
            raise BackgroundDesktopError("a program is a Chromium browser or an Electron app, not both")
        if chromium:
            cleaned, pages, profile = self._chromium_argv(cleaned)
        elif electron:
            cleaned = self._electron_argv(cleaned)
        info, page, control = self._open_pages_and_launch(
            cleaned, cwd, unmodified, pictured_inside=not (chromium or electron or unmodified))
        with self._lock:
            self._processes[int(info.dwProcessId)] = info.hProcess
        self._states.launched(int(info.dwProcessId), page)
        self._controls_pages.launched(int(info.dwProcessId), control)
        if chromium:
            self._thread.call(self._chromium.open_pages, profile, pages)
        return {"pid": int(info.dwProcessId), "argv": cleaned, "desktop": self.name, "mode": self.mode}

    def _open_pages_and_launch(self, cleaned: List[str], cwd: Optional[str], unmodified: bool,
                               pictured_inside: bool) -> Tuple[Any, Any, Any]:
        """Make the state and control pages, start the program with both in its environment, and return the
        process with the two pages; close the pages if the launch fails."""
        page, control = self._states.new_page(), self._controls_pages.new_page()
        extra = {**(page.environment if page is not None else {}),
                 **(control.environment if control is not None else {})}
        try:
            info = self._created(cleaned, cwd, extra, unmodified)
            self._start(cleaned[0], info, pictured_inside=pictured_inside)
        except BaseException:
            for opened in (page, control):
                if opened is not None:
                    opened.close()
            raise
        return info, page, control

    def _created(self, cleaned: List[str], cwd: Optional[str], extra_env: Mapping[str, str], unmodified: bool) -> Any:
        """The program made, suspended, on this desktop, with the environment launched programs get."""
        from je_auto_control.utils.background_desktop import _win32
        cleaned, extra_env = _venv.direct(cleaned, extra_env, needed=self._parker is not None)
        startup = self._startup_info()
        info = _win32.ProcessInformation()
        command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cleaned))
        flags = _win32.CREATE_SUSPENDED | _win32.CREATE_NO_WINDOW | _win32.CREATE_UNICODE_ENVIRONMENT
        machine = _program_machine(cleaned[0])
        environment, layered = _launch_environment(machine, extra_env, unmodified)
        if layered:
            family = machine == 0xAA64
            if family not in self._held_layers:
                from je_auto_control.utils.background_desktop import _vk_layer
                if _vk_layer.hold(machine):           # an elevated program needs the layer listed
                    self._held_layers[family] = machine
        if not self._api.kernel32.CreateProcessW(None, command_line, None, None, False, flags, environment, cwd,
                                                 ctypes.byref(startup), ctypes.byref(info)):
            raise BackgroundDesktopError(f"could not start {cleaned[0]!r} (error {_win32.last_error()})")
        self._inside.created(int(info.dwProcessId), unmodified)
        return info

    def _park_point(self) -> Optional[Tuple[int, int]]:
        """Where the off-screen mode parks windows, in physical pixels; None in the hidden mode."""
        if self._parker is None:
            return None
        from je_auto_control.utils.background_desktop._offscreen import park_point
        point = park_point()
        return int(point.x), int(point.y)

    def _start(self, program: str, info: Any, pictured_inside: bool) -> None:
        """Hold a program made suspended in the session's job, set it up and let it run."""
        from je_auto_control.utils.background_desktop import _win32
        kernel32, pid = self._api.kernel32, int(info.dwProcessId)
        try:
            if not kernel32.AssignProcessToJobObject(self._job, info.hProcess):
                kernel32.TerminateProcess(info.hProcess, 1)
                raise BackgroundDesktopError(f"could not hold {program!r} in the desktop's job "
                                             f"(error {_win32.last_error()})")
            if self._parker is not None:
                self._parker.watch(pid)
            if pictured_inside:                # a browser or Electron app is pictured through DevTools
                self._inside.launching(pid, self._park_point())
            kernel32.ResumeThread(info.hThread)
            if pictured_inside:
                self._inside.launched(pid)
        finally:
            kernel32.CloseHandle(info.hThread)

    def _electron_argv(self, argv: List[str]) -> List[str]:
        """An Electron app's argv for this session: its own arguments as they were, then DevTools on a port
        of its own and a profile of its own (an app that allows one instance would otherwise hand the
        launch to a copy the user has open). It opens its windows itself, so it is not started windowless."""
        cleaned = [*argv, *self.chromium_flags(), "--remote-debugging-port=0"]
        profile = _named_profile(cleaned)
        if profile is None:
            profile = self._chromium_profile()
            cleaned.append(f"--user-data-dir={profile}")
        self._chromium.add(profile)
        return cleaned

    def _chromium_argv(self, argv: List[str]) -> Tuple[List[str], List[str], str]:
        """A Chromium browser's argv for this session: DevTools on a port of its own, a profile of its own,
        and no window of its own at start; the pages it was given open afterwards, through DevTools, in
        windows made in the background, so the browser never takes the keyboard focus."""
        pages = [part for part in argv[1:] if not part.startswith("-")]
        flags = [part for part in argv[1:] if part.startswith("-")]
        cleaned = [argv[0], *flags, *self.chromium_flags(), "--remote-debugging-port=0", "--no-startup-window"]
        profile = _named_profile(cleaned)
        if profile is None:
            profile = self._chromium_profile()
            cleaned.append(f"--user-data-dir={profile}")
        self._chromium.add(profile)
        return cleaned, pages, profile

    def screen_state(self) -> Dict[str, Any]:
        """Whether the user's screen is being composed: ``display`` (on, off, dimmed, unknown) and
        ``session_locked``. Off-screen, a GPU-drawn window has a picture only while it is."""
        from je_auto_control.utils.background_desktop._screen import session_locked
        display = getattr(getattr(self._parker, "display", None), "state", "unknown")
        return {"display": display, "session_locked": session_locked(),
                "composed": display in ("on", "dimmed") and not session_locked()}

    def _wake_if_dark(self) -> None:
        from je_auto_control.utils.background_desktop._screen import wake_display
        watcher = self._parker.display
        deadline = time.monotonic() + _FIRST_STATE_WAIT_S        # Windows reports the state on registering
        while watcher.state == "unknown" and time.monotonic() < deadline:
            time.sleep(0.05)
        if watcher.state == "off":
            self._woke_display = True
            if not wake_display(watcher):
                autocontrol_logger.warning("background desktop %s: the display did not come back on", self.name)

    def watch_noninterference(self, monitor: Any = None) -> Any:
        """Watch, as a context manager, whether what is done here disturbs the user; ``evidence`` says after it.

        What the user does meanwhile counts as theirs: the verdict is ``disturbed`` only when a program of
        this session was in the foreground, or the session sent real input (``wake_display`` does; see
        :mod:`je_auto_control.utils.process_memory.noninterference`).
        """
        from je_auto_control.utils.process_memory.noninterference import DesktopNoninterferenceMonitor
        return (monitor or DesktopNoninterferenceMonitor()).watch(owns=self._in_job,
                                                                  sent_input=lambda: self._woke_display)

    def _chromium_profile(self) -> str:
        """A fresh profile folder, deleted when the session closes.

        Without a profile of its own a Chromium browser hands the request to the one the user already
        has open, which then opens it in a window on the user's screen, and the launched process exits.
        """
        from je_auto_control.utils.background_desktop._folders import new_folder
        folder = new_folder("chromium")
        with self._lock:
            self._profiles.append(folder)
        return folder

    def chromium_flags(self) -> List[str]:
        """Switches that make a Chromium browser behave here.

        Its page's controls are exposed to UI Automation (it builds that tree only when asked), a window
        that nothing shows keeps drawing, and off-screen its first window opens at the parking place:
        Chromium places its window itself, where it was last, rather than starting it minimized.
        """
        flags = ["--force-renderer-accessibility", "--disable-backgrounding-occluded-windows",
                 "--disable-features=CalculateNativeWinOcclusion"]
        if self._parker is not None:
            from je_auto_control.utils.background_desktop._offscreen import park_point
            point = park_point()
            flags.append(f"--window-position={point.x},{point.y}")
        return flags

    def _startup_info(self) -> Any:
        """Hidden: start on the desktop. Off-screen: first window minimized and unactivated, at the parking place."""
        from je_auto_control.utils.background_desktop import _win32
        startup = _win32.StartupInfo()
        startup.cb = ctypes.sizeof(startup)
        if self._parker is None:
            startup.lpDesktop = f"WinSta0\\{self.name}"
            return startup
        from je_auto_control.utils.background_desktop._offscreen import park_point
        point = park_point()
        startup.dwFlags = _win32.STARTF_USESHOWWINDOW | _win32.STARTF_USEPOSITION
        startup.wShowWindow = _win32.SW_SHOWMINNOACTIVE      # first window minimized; the parker restores it
        startup.dwX, startup.dwY = point.x & 0xFFFFFFFF, point.y & 0xFFFFFFFF
        return startup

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
        """The visible windows on this desktop (off-screen: of the programs launched here), front to back."""
        from je_auto_control.utils.background_desktop import _windows
        self._check_open()
        if self._parker is not None:
            return self._thread.call(_windows.describe_windows, self._parker.settled_windows())
        return self._thread.call(lambda: _windows.describe_windows(_windows.desktop_windows(self._handle)))

    def program_windows(self) -> List[Dict[str, Any]]:
        """The visible windows of the programs launched here (the processes of the desktop's job), front to back.

        A hidden desktop can also show windows of other processes; a caller that must reach only the program
        it launched (a regression run) lists these.
        """
        listed = self.windows()
        if self._parker is not None:                    # off-screen: windows() lists the job's alone
            return listed
        return [window for window in listed if self._in_job(int(window.get("pid") or 0))]

    def answers(self, window: Any) -> bool:
        """Whether a window's program handles its messages now (not while it starts up, works or hangs)."""
        from je_auto_control.utils.background_desktop import _windows
        return self._thread.call(_windows.answers, self._resolve(window))

    def wait_window(self, window: Any = None, gone: bool = False, control_text: Optional[str] = None,
                    timeout: float = DEFAULT_WAIT_S, poll: float = 0.1) -> Dict[str, Any]:
        """Wait until a window shows and answers, or one of its controls holds ``control_text``; with ``gone``
        until it no longer does (see :func:`~je_auto_control.utils.background_desktop._wait.wait_for_window`).
        """
        return wait_for_window(self, window, gone, control_text, timeout, poll)

    def _resolve(self, window: Any) -> int:
        from je_auto_control.utils.background_desktop._choose import choose_window
        return choose_window(self.windows(), window)

    def capture(self, window: Any = None) -> Any:
        """A :class:`~je_auto_control.utils.background_desktop._capture.DesktopCapture` of one window.

        ``window`` is a handle from :meth:`windows`, text its title contains, or
        ``None`` for the frontmost window.
        """
        hwnd = self._resolve(window)
        picture = self._thread.call(self._chromium.capture, hwnd)
        pid = self._pid_of(hwnd)
        if self._inside.worth_trying(hwnd, pid, picture, self.mode == "hidden"):
            return self._inside.fill(hwnd, pid, picture) or picture
        return picture

    def _pid_of(self, hwnd: int) -> int:
        from ctypes import wintypes
        pid = wintypes.DWORD()
        self._api.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)

    def _in_job(self, pid: int) -> bool:
        """Whether a process belongs to this session's job (a program it launched, or one of theirs)."""
        from ctypes import wintypes
        from je_auto_control.utils.background_desktop import _win32
        if not self._job:                               # closed: a null job would mean "any job"
            return False
        handle = self._api.kernel32.OpenProcess(_win32.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        member = wintypes.BOOL(False)
        try:
            self._api.kernel32.IsProcessInJob(handle, self._job, ctypes.byref(member))
        finally:
            self._api.kernel32.CloseHandle(handle)
        return bool(member.value)

    def _runs_here(self, pid: int) -> bool:
        """Whether a process belongs to this session and still runs."""
        from je_auto_control.utils.background_desktop._folders import process_running
        return self._in_job(pid) and process_running(pid)

    def state(self, expect: Optional[Mapping[str, Any]] = None, timeout: float = DEFAULT_WAIT_S, poll: float = 0.1,
              program: Optional[int] = None, probe: Any = None) -> Any:
        """The state a program launched here publishes about itself (``je_auto_control.publish_state``).

        ``expect`` waits until those fields hold those values; an empty one waits for the first state.
        ``program`` is the pid a launch returned, for when several programs here publish. Returns a
        :class:`~je_auto_control.utils.state_page.page.PageState`. With ``probe`` (a
        :class:`~je_auto_control.utils.process_memory.located_probe.ProgramProbe`; Windows) the fields are
        read from the memory of a program that publishes none, as a ``ProbedState``, without a revision.
        """
        self._check_open()
        if probe is not None and self._probes is None:
            raise BackgroundDesktopError("program probes are read on Windows only")
        states = self._states if probe is None else self._probes.using(probe)
        return states.read(program) if expect is None else states.wait(expect, program, timeout, poll)

    def control(self, fields: Mapping[str, Any], program: Optional[int] = None, schema: str = "control",
                version: int = 1) -> Dict[str, Any]:
        """Write a command to a program launched here that reads its control page (``je_auto_control.read_control``).

        ``fields`` are the named values in force (1-64 text, whole-number, truth or null values), written to
        the program's control page as one delivery. ``program`` is the pid a launch returned, for when several
        run here; ``schema`` and ``version`` name the contract the program checks. The program keeps only the
        fields it allowed and decides what to do; its own memory is never touched, and a program that does not
        read its page is unaffected. Returns ``revision`` too, the number the program reads this command under.
        """
        self._check_open()
        return self._controls_pages.write(fields, program, schema=schema, version=version)

    def click(self, window: Any, x: int, y: int, button: str = "left", double: bool = False) -> Dict[str, Any]:
        """Click at (``x``, ``y``) of the window's picture, as :meth:`capture` returns it."""
        return self._clipboard.note(self._thread.call(self._chromium.click, self._resolve(window), int(x), int(y),
                                                      str(button), bool(double)))

    def type_text(self, window: Any, text: str) -> Dict[str, Any]:
        """Type text into the control that has the window's keyboard focus."""
        return self._clipboard.note(self._thread.call(self._chromium.type_text, self._resolve(window), str(text)))

    def press_key(self, window: Any, key: str) -> Dict[str, Any]:
        """Press one named key (``enter``, ``tab``, ``f5``, ``left`` …) or chord (``ctrl+s``, ``alt+f4``,
        ``ctrl+shift+tab``) in the window's focused control.

        A program that copies by it replaces what the user copied, and the result then says
        ``clipboard_replaced``: :meth:`copy_text` and :meth:`paste_text` leave the user theirs.
        """
        return self._clipboard.note({**self._press(self._resolve(window), key), "key": key})

    def _press(self, hwnd: int, key: str, command: Optional[str] = None) -> Any:
        names, last = _chord_parts(key)
        held, virtual_key = _chord(key)
        return self._thread.call(self._chromium.press_key, hwnd, last, virtual_key, names, held, command)

    def paste_text(self, window: Any, text: str, key: str = "ctrl+v",
                   timeout: float = CLIPBOARD_WAIT_S) -> Dict[str, Any]:
        """Paste text into the window's focused control, and give the user their own clipboard back.

        For programs that take no typed or set text. ``key`` is what makes the program paste. One session
        on the machine does this at a time; see :mod:`._clipboard_turn` for what the user keeps.
        """
        return self._take_turn(window, key, "paste", timeout, str(text))

    def copy_text(self, window: Any, key: str = "ctrl+c", timeout: float = CLIPBOARD_WAIT_S) -> Dict[str, Any]:
        """The text the program copies when ``key`` is pressed, with the user given their own clipboard back."""
        return self._take_turn(window, key, "copy", timeout)

    def _take_turn(self, window: Any, key: str, command: str, timeout: float, *text: str) -> Dict[str, Any]:
        from je_auto_control.utils.background_desktop import _windows
        from je_auto_control.utils.background_desktop._clipboard_turn import ClipboardTurns
        hwnd = self._resolve(window)
        _chord(key)                                     # an unknown key is refused before anything is touched
        if not self._thread.call(_windows.answers, hwnd):
            raise BackgroundDesktopError(f"window {hwnd} is not answering, so it was not told to {command}")
        turn = getattr(ClipboardTurns(self._in_job), command)
        done = turn(*text, lambda: self._press(hwnd, key, command),
                    lambda: self._thread.call(_windows.answers, hwnd), float(timeout))
        self._clipboard.seen()
        return {"window": hwnd, "key": key, **done}

    def set_text(self, window: Any, x: int, y: int, text: str) -> Dict[str, Any]:
        """Set the text of the control at (``x``, ``y``) of the window's picture, through UI Automation.

        Nothing is typed, so it works where posted keys do not (a Chromium page whose window is not
        focused) and moves no focus. Returns the control it set.
        """
        return self._act(window, x, y, str(text))

    def invoke(self, window: Any, x: int, y: int) -> Dict[str, Any]:
        """Press the button, flip the check box or choose the item at (``x``, ``y``), through UI Automation.

        Unlike :meth:`click`, nothing is clicked, so a program that activates itself when clicked (Chromium)
        does not take the keyboard focus. Returns the control and what was done.
        """
        return self._act(window, x, y, None)

    def _act(self, window: Any, x: int, y: int, text: Optional[str]) -> Dict[str, Any]:
        from je_auto_control.utils.background_desktop import _windows
        hwnd = self._resolve(window)
        origin = self._thread.call(_windows.window_origin, hwnd)
        return self._clipboard.note(self._thread.call(self._chromium.act, hwnd, origin, (int(x), int(y)), text))

    def controls(self, window: Any = None, max_depth: int = DEFAULT_MAX_DEPTH,
                 max_nodes: int = DEFAULT_MAX_NODES) -> List[Dict[str, Any]]:
        """The window's controls through UI Automation, with rectangles in its picture's coordinates."""
        from je_auto_control.utils.background_desktop import _controls, _windows
        hwnd = self._resolve(window)
        origin = self._thread.call(_windows.window_origin, hwnd)
        return self._thread.call(_controls.read_controls, hwnd, origin, int(max_depth), int(max_nodes))

    def close(self) -> Dict[str, Any]:
        """Kill everything launched here, stop the desktop's thread and close the desktop. Safe to call twice.

        Every step is taken whatever another does. ``released`` is ``False`` when a call still held the
        desktop's thread, killed programs or not: the desktop itself is then closed once that call returns.
        """
        with self._lock:
            if self._closed:
                return {"desktop": self.name, "closed": True, "launched": 0, "released": self._handle is None}
            self._closed = True
            launched = len(self._processes)
        self._api.kernel32.TerminateJobObject(self._job, 1)
        ended = self._thread.stop()
        for step in (self._stop_parker, self._inside.close, self._release_layers, self._release_programs,
                     self._remove_profiles, self._states.close, self._controls_pages.close, self._probes.close):
            self._take_step(step)
        self._slot.release()
        if ended:
            self._release_place()
        else:
            autocontrol_logger.warning("background desktop %s: a call still holds its thread", self.name)
            threading.Thread(target=self._release_place_later, name=f"background-desktop-release-{self.name}",
                             daemon=True).start()
        autocontrol_logger.info("background desktop %s closed", self.name)
        return {"desktop": self.name, "closed": True, "launched": launched, "released": ended}

    def _take_step(self, step: Callable[[], None]) -> None:
        """One step of closing: what it fails at is logged, and the steps after it still run."""
        try:
            step()
        except (OSError, AutoControlException) as error:
            autocontrol_logger.warning("background desktop %s: a step of closing it failed: %r", self.name, error)

    def _stop_parker(self) -> None:
        if self._parker is not None:
            self._parker.stop()

    def _release_layers(self) -> None:
        if self._held_layers:
            from je_auto_control.utils.background_desktop import _vk_layer
            held, self._held_layers = self._held_layers, {}
            for machine in held.values():
                _vk_layer.release(machine)

    def _remove_profiles(self) -> None:
        """Delete the Chromium profiles made for this session; a browser just killed may hold a file a moment."""
        for folder in self._profiles:
            for _attempt in range(_PROFILE_REMOVE_TRIES):
                shutil.rmtree(folder, ignore_errors=True)
                if not os.path.exists(folder):
                    break
                time.sleep(_PROFILE_REMOVE_WAIT_S)
            else:
                autocontrol_logger.warning("could not delete the Chromium profile %s", folder)
        self._profiles = []

    def _release_programs(self) -> None:
        """Close the launched programs' handles and the job's (which kills what is left of them)."""
        kernel32 = self._api.kernel32
        with self._lock:
            handles, self._processes = list(self._processes.values()), {}
        for handle in handles:
            kernel32.CloseHandle(handle)
        job = getattr(self, "_job", None)
        if job:
            kernel32.CloseHandle(job)
            self._job = None

    def _release_place_later(self) -> None:
        """Windows closes no desktop a thread still sits on: wait for the thread, then close it."""
        self._thread.join()
        self._release_place()

    def _release_place(self) -> None:
        if self._handle:
            self._api.user32.CloseDesktop(self._handle)
            self._handle = None

    def __enter__(self) -> "BackgroundDesktop":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()


_MODIFIER_ALIASES = {"control": "ctrl", "menu": "alt", "cmd": "win", "meta": "win", "super": "win"}


#: The modifiers a chord may hold.
MODIFIER_NAMES = ("ctrl", "shift", "alt", "win")


def _chord_parts(key: str) -> Tuple[List[str], str]:
    """``ctrl+shift+s`` as (its modifiers' names, its key's name)."""
    parts = [part.strip().lower() for part in str(key).split("+")]
    if len(parts) == 1 or not all(parts):           # one key, or "+" itself
        return [], str(key).strip()
    *names, last = parts
    names = [_MODIFIER_ALIASES.get(name, name) for name in names]
    for name in names:
        if name not in MODIFIER_NAMES:
            raise BackgroundDesktopError(f"{name!r} in {key!r} is not a modifier (ctrl, shift, alt, win)")
    return names, last


def _chord(key: str) -> Tuple[Tuple[int, ...], int]:
    """``ctrl+shift+s`` as (the modifier keys to hold, the key's code)."""
    from je_auto_control.utils.background_desktop._windows import MODIFIERS
    names, last = _chord_parts(key)
    return tuple(code for name in names for code in MODIFIERS[name]), _virtual_key(last)


def _named_profile(argv: Sequence[str]) -> Optional[str]:
    """The profile folder an argv names with ``--user-data-dir=``, if it names one."""
    for part in argv:
        if part.startswith("--user-data-dir="):
            return part.split("=", 1)[1].strip('"')
    return None


def _virtual_key(key: str) -> int:
    """The Windows virtual-key code of a key name, by the same table the rest of the library types with."""
    from je_auto_control.wrapper.platform_wrapper import keyboard_keys_table
    name = str(key).strip().lower()
    try:
        return int(keyboard_keys_table[name])
    except KeyError:
        raise BackgroundDesktopError(f"unknown key {key!r}") from None
