"""Linux's background desktop: an Xvfb display of the session's own, which nobody looks at.

Xvfb is an X server that draws into memory. Programs launched in the session get its ``DISPLAY`` (and
are told to use X11 even on a Wayland desktop), so their windows open there; pictures come from the
server itself (``GetImage``), and clicks, text and keys from its XTEST extension, so the user's screen,
pointer and keyboard are another server's and are never touched. Software OpenGL draws into the same
memory, so GPU-drawn applications have pictures too: the Windows off-screen mode has no use here.

The display only accepts clients holding a random cookie, written to a file only the user can read, so
no other program on the machine can see it or type into it. Every program is started in a process group
of its own, and closing the session ends those groups and the server; if this process dies first,
:mod:`._guardian` does.
"""
import os
import secrets
import select
import shutil
import signal
import subprocess  # nosec B404  # reason: starts Xvfb and the session's programs from argv lists
import sys
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from je_auto_control.utils.background_desktop._guardian import Guardian
from je_auto_control.utils.background_desktop._slots import require_slot
from je_auto_control.utils.background_desktop._program_controls import ProgramControls
from je_auto_control.utils.background_desktop._states import ProgramStates
from je_auto_control.utils.background_desktop._x11_names import xauthority_entries
from je_auto_control.utils.background_desktop.desktop import (
    DEFAULT_MAX_DEPTH, DEFAULT_MAX_NODES, BackgroundDesktop, _chord_parts, _checked_name, _clean_argv,
    _clean_directory, _named_profile,
)
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

if sys.platform != "linux":
    raise ImportError("the Xvfb background desktop is Linux's")

#: The virtual screen's size and depth.
SCREEN = "1920x1080x24"
#: How long Xvfb may take to say which display it took, and programs to end when asked.
_START_WAIT_S = 10.0
_END_WAIT_S = 3.0
#: How long a raised window is given to draw itself again before its picture is taken.
_RAISE_SETTLE_S = 0.1
#: How often a program told to copy is looked at.
_COPY_POLL_S = 0.05
_COOKIE_BYTES = 16
#: Settings that keep a program on X11 (and accessible) whatever desktop the user runs.
_X11_ENVIRONMENT = {"XDG_SESSION_TYPE": "x11", "GDK_BACKEND": "x11", "QT_QPA_PLATFORM": "xcb",
                    "SDL_VIDEODRIVER": "x11", "MOZ_ENABLE_WAYLAND": "0", "ELECTRON_OZONE_PLATFORM_HINT": "x11",
                    "NO_AT_BRIDGE": "0", "QT_LINUX_ACCESSIBILITY_ALWAYS_ON": "1", "QT_ACCESSIBILITY": "1"}


def xvfb_support() -> Dict[str, Any]:
    """Whether an Xvfb session can be opened here, and what to install when it cannot."""
    if shutil.which("Xvfb") is None:
        return {"available": False, "platform": sys.platform,
                "reason": "background desktops on Linux need Xvfb (the xvfb package)"}
    try:
        import Xlib.display  # noqa: F401  # pylint: disable=import-outside-toplevel,unused-import  # reason: probe
    except ImportError:
        return {"available": False, "platform": sys.platform,
                "reason": "background desktops on Linux need python-Xlib"}
    return {"available": True, "platform": sys.platform, "reason": ""}


def _start_server(authority: str) -> Tuple["subprocess.Popen[bytes]", int]:
    """Start Xvfb on a display it picks, accepting only the cookie in ``authority``; the process and number."""
    read_end, write_end = os.pipe()
    try:
        server = subprocess.Popen(  # nosec B603 B607  # reason: a fixed argv; Xvfb found on PATH
            ["Xvfb", "-displayfd", str(write_end), "-screen", "0", SCREEN, "-nolisten", "tcp", "-noreset",
             "-auth", authority],
            pass_fds=(write_end,), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
    finally:
        os.close(write_end)
    try:
        answer = b""
        deadline = time.monotonic() + _START_WAIT_S
        while not answer.endswith(b"\n") and time.monotonic() < deadline:
            ready, _, _ = select.select([read_end], [], [], deadline - time.monotonic())
            chunk = os.read(read_end, 16) if ready else b""
            if not chunk:
                break
            answer += chunk
    finally:
        os.close(read_end)
    if not answer.strip().isdigit():
        _end_group(server)
        raise BackgroundDesktopError("Xvfb did not start")
    return server, int(answer)


def _end_group(process: "subprocess.Popen[bytes]") -> None:
    """End a process and every process of its group: politely, then not."""
    for sig, wait in ((signal.SIGTERM, _END_WAIT_S), (signal.SIGKILL, _END_WAIT_S)):
        try:
            os.killpg(process.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        try:
            process.wait(wait)
            return
        except subprocess.TimeoutExpired:
            continue


class XvfbDesktop(BackgroundDesktop):
    """A session on an Xvfb display of its own (see the module's description)."""

    def __init__(self, name: Optional[str] = None, mode: str = "hidden",   # pylint: disable=super-init-not-called
                 wake_display: bool = False) -> None:
        """Start the display (``mode`` must be ``hidden``; ``wake_display`` has nothing to wake here)."""
        if mode != "hidden":
            raise BackgroundDesktopError("on Linux every window draws on the session's Xvfb display, GPU-drawn "
                                         "ones included: use mode='hidden'")
        del wake_display
        from je_auto_control.utils.background_desktop._worker import DesktopThread
        self.name, self.mode = _checked_name(name), mode
        self._lock = threading.Lock()
        self._processes: Dict[int, Any] = {}
        self._profiles: List[str] = []
        self._closed = self._woke_display = False
        self._slot = require_slot()
        self._folder = tempfile.mkdtemp(prefix="autocontrol-xvfb-")
        self._authority = os.path.join(self._folder, "Xauthority")
        self._display: Any = None
        self._keyboard: Any = None
        self._guardian = Guardian()
        self._guardian.folder(self._folder)
        self._states = ProgramStates(self._runs_here, self._guardian.folder)
        self._controls_pages = ProgramControls(self._runs_here, self._guardian.folder)
        cookie = secrets.token_bytes(_COOKIE_BYTES)
        try:
            descriptor = os.open(self._authority, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(xauthority_entries(0, cookie))     # rewritten once the display number is known
            self._server, self.number = _start_server(self._authority)
            self._guardian.started(self._server.pid)
            with open(self._authority, "wb") as handle:
                handle.write(xauthority_entries(self.number, cookie))
            self._thread = DesktopThread(lambda: self._connect(cookie), self.name, self._disconnect)
        except BaseException:
            self._release()
            raise
        autocontrol_logger.info("background desktop %s opened on Xvfb :%d", self.name, self.number)

    def _connect(self, cookie: bytes) -> Optional[str]:
        """On the session's thread: open the display with the session's cookie."""
        from je_auto_control.utils.background_desktop._xcookie import open_display
        from je_auto_control.utils.background_desktop._xinput import Keyboard
        try:
            self._display = open_display(self.number, cookie)
        except Exception as error:  # noqa: BLE001  # reason: reported to the caller as the open's failure
            return f"could not open Xvfb :{self.number}: {error!r}"
        if not self._display.has_extension("XTEST"):
            return "the Xvfb display has no XTEST extension to type and click with"
        self._keyboard = Keyboard(self._display)
        return None

    def _disconnect(self) -> None:
        """On the session's thread, last: close the connection to the display."""
        self._display.close()

    # --- programs --------------------------------------------------------

    def _environment(self) -> Dict[str, str]:
        environment = dict(os.environ)
        environment.pop("WAYLAND_DISPLAY", None)
        environment.update(_X11_ENVIRONMENT, DISPLAY=f":{self.number}", XAUTHORITY=self._authority)
        modules = [module for module in environment.get("GTK_MODULES", "").split(":") if module]
        environment["GTK_MODULES"] = ":".join(dict.fromkeys(modules + ["gail", "atk-bridge"]))
        return environment

    def launch(self, argv: Sequence[Any], working_directory: Optional[str] = None,
               chromium: bool = False, electron: bool = False, unmodified: bool = False) -> Dict[str, Any]:
        """Start a program on the session's display (argv list, no shell) in a process group of its own.

        ``chromium`` / ``electron`` add what a Chromium browser or an Electron app needs here: X11 even on
        Wayland, its page exposed to AT-SPI, and a profile of its own (another copy would take the launch).
        ``unmodified`` changes nothing here: no library is loaded into any program.
        """
        del unmodified
        self._check_open()
        cleaned, cwd = _clean_argv(argv), _clean_directory(working_directory)
        if chromium or electron:
            cleaned += self.chromium_flags()
            if _named_profile(cleaned) is None:
                cleaned.append(f"--user-data-dir={self._chromium_profile()}")
        page, control = self._states.new_page(), self._controls_pages.new_page()
        environment = {**self._environment(), **(page.environment if page is not None else {}),
                       **(control.environment if control is not None else {})}
        try:
            process = subprocess.Popen(  # nosec B603  # reason: the caller's argv list, no shell
                cleaned, cwd=cwd, env=environment, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as error:
            for opened in (page, control):
                if opened is not None:
                    opened.close()
            raise BackgroundDesktopError(f"could not start {cleaned[0]!r}: {error}") from error
        self._guardian.started(process.pid)
        with self._lock:
            self._processes[process.pid] = process
        self._states.launched(process.pid, page)
        self._controls_pages.launched(process.pid, control)
        return {"pid": process.pid, "argv": cleaned, "desktop": self.name, "mode": self.mode}

    def chromium_flags(self) -> List[str]:
        """Switches a Chromium browser needs here: X11 even on Wayland, and its page exposed to AT-SPI."""
        return ["--ozone-platform=x11", "--force-renderer-accessibility", "--no-first-run",
                "--no-default-browser-check"]

    def processes(self) -> List[Dict[str, Any]]:
        """The programs launched here: pid, whether it still runs, and its exit code once it has ended."""
        with self._lock:
            launched = dict(self._processes)
        listed = []
        for pid, process in launched.items():
            code = process.poll()
            listed.append({"pid": pid, "running": code is None, "exit_code": code})
        return listed

    def _groups(self) -> Set[int]:
        with self._lock:
            return set(self._processes)                 # each program leads a group of its own pid

    # --- windows -----------------------------------------------------------

    def _windows_now(self) -> List[Dict[str, Any]]:
        from Xlib import X
        display = self._display
        root = display.screen().root
        net_name, utf8 = display.intern_atom("_NET_WM_NAME"), display.intern_atom("UTF8_STRING")
        net_pid = display.intern_atom("_NET_WM_PID")
        listed = []
        for window in reversed(root.query_tree().children):      # the stacking order, front first
            try:
                if window.get_attributes().map_state != X.IsViewable:
                    continue
                geometry = window.get_geometry()
                if geometry.width <= 1 or geometry.height <= 1:
                    continue
                origin = root.translate_coords(window, 0, 0)
                name = window.get_full_property(net_name, utf8)
                title = name.value.decode("utf-8", "replace") if name else (window.get_wm_name() or "")
                pid = window.get_full_property(net_pid, X.AnyPropertyType)
                wm_class = window.get_wm_class()
            except Exception:  # noqa: BLE001  # nosec B112  # reason: a window destroyed while it was read is left out
                continue
            listed.append({"window": int(window.id), "title": str(title),
                           "class_name": wm_class[1] if wm_class else "",
                           "pid": int(pid.value[0]) if pid else 0,
                           "rect": [origin.x, origin.y, geometry.width, geometry.height]})
        return listed

    def windows(self) -> List[Dict[str, Any]]:
        """The visible top-level windows of the session's display, front to back."""
        self._check_open()
        return self._thread.call(self._windows_now)

    def program_windows(self) -> List[Dict[str, Any]]:
        """The windows of the programs launched here: every window of the session's own display."""
        return self.windows()

    def answers(self, window: Any) -> bool:
        """Whether the window is there: X has no message a program must answer."""
        self._resolve(window)
        return True

    def _window(self, hwnd: int) -> Any:
        return self._display.create_resource_object("window", hwnd)

    def _origin(self, hwnd: int) -> Tuple[int, int]:
        origin = self._display.screen().root.translate_coords(self._window(hwnd), 0, 0)
        return origin.x, origin.y

    def _title(self, hwnd: int) -> str:
        return next((entry["title"] for entry in self._windows_now() if entry["window"] == hwnd), "")

    # --- seeing ------------------------------------------------------------

    def _capture_now(self, hwnd: int) -> Any:
        from PIL import Image
        from Xlib import X
        from je_auto_control.utils.background_desktop._picture import DesktopCapture, is_blank
        window = self._window(hwnd)
        window.configure(stack_mode=X.Above)            # nothing over it: X keeps no picture of what is covered
        self._display.sync()
        time.sleep(_RAISE_SETTLE_S)
        geometry = window.get_geometry()
        width, height = geometry.width, geometry.height
        raw = window.get_image(0, 0, width, height, X.ZPixmap, 0xFFFFFFFF)
        image = Image.frombytes("RGB", (width, height), raw.data, "raw", "BGRX")
        origin = self._origin(hwnd)
        return DesktopCapture(window=hwnd, image=image, rect=(origin[0], origin[1], width, height),
                              client_rect=(0, 0, width, height), blank=is_blank(image, (0, 0, width, height)))

    def capture(self, window: Any = None) -> Any:
        """A picture of one window, from the X server itself (the window is raised first)."""
        return self._thread.call(self._capture_now, self._resolve(window))

    def screen_state(self) -> Dict[str, Any]:
        """An Xvfb display is always drawn: there is no display to turn off and no session to lock."""
        return {"display": "on", "session_locked": False, "composed": True}

    def _in_job(self, _pid: int) -> bool:
        """No program here can be in the user's foreground: that is another X server's."""
        return False

    def _runs_here(self, pid: int) -> bool:
        """Whether a process is in the group of a program launched here and still runs."""
        self.processes()                                # reaps the ones that have ended
        try:
            return os.getpgid(pid) in self._groups()
        except (ProcessLookupError, PermissionError):
            return False

    def controls(self, window: Any = None, max_depth: int = DEFAULT_MAX_DEPTH,
                 max_nodes: int = DEFAULT_MAX_NODES) -> List[Dict[str, Any]]:
        """The window's controls through AT-SPI, with rectangles in its picture's coordinates."""
        from je_auto_control.utils.background_desktop._xcontrols import read_controls
        hwnd = self._resolve(window)
        title = self._thread.call(self._title, hwnd)
        return read_controls(self._groups(), title, int(max_depth), int(max_nodes))

    def _act(self, window: Any, x: int, y: int, text: Optional[str]) -> Dict[str, Any]:
        from je_auto_control.utils.background_desktop._xcontrols import act_on_control
        hwnd = self._resolve(window)
        title = self._thread.call(self._title, hwnd)
        return act_on_control(self._groups(), title, (int(x), int(y)), text)

    # --- input -------------------------------------------------------------

    def _focus(self, hwnd: int) -> None:
        """Give the window the display's keyboard focus (there is no window manager to do it)."""
        from Xlib import X
        self._window(hwnd).set_input_focus(X.RevertToPointerRoot, X.CurrentTime)
        self._display.sync()

    def _click_now(self, hwnd: int, x: int, y: int, button: str, double: bool) -> Dict[str, Any]:
        from je_auto_control.utils.background_desktop._xinput import click
        geometry = self._window(hwnd).get_geometry()
        if not (0 <= x < geometry.width and 0 <= y < geometry.height):
            raise BackgroundDesktopError(f"({x}, {y}) is outside the window's {geometry.width}x{geometry.height} "
                                         "picture")
        self._focus(hwnd)
        origin = self._origin(hwnd)
        return {"window": hwnd, **click(self._display, origin[0] + x, origin[1] + y, button, double)}

    def click(self, window: Any, x: int, y: int, button: str = "left", double: bool = False) -> Dict[str, Any]:
        """Click at (``x``, ``y``) of the window's picture with the display's own pointer."""
        return self._thread.call(self._click_now, self._resolve(window), int(x), int(y), str(button), bool(double))

    def type_text(self, window: Any, text: str) -> Dict[str, Any]:
        """Type text into the window with the display's own keyboard."""
        hwnd = self._resolve(window)

        def typed() -> Dict[str, Any]:
            self._focus(hwnd)
            return {"window": hwnd, "characters": self._keyboard.type_text(str(text))}
        return self._thread.call(typed)

    def press_key(self, window: Any, key: str) -> Dict[str, Any]:
        """Press one named key or chord (``ctrl+s``) in the window with the display's own keyboard."""
        hwnd = self._resolve(window)
        modifiers, name = _chord_parts(key)

        def pressed() -> Dict[str, Any]:
            self._focus(hwnd)
            return {"window": hwnd, "key": key, "modifiers": self._keyboard.press(name, modifiers)}
        return self._thread.call(pressed)

    def _take_turn(self, window: Any, key: str, command: str, timeout: float, *text: str) -> Dict[str, Any]:
        """Paste or copy: the display has a clipboard of its own, which nobody has to be given back."""
        from je_auto_control.utils.clipboard.clipboard import _linux_cmd, _linux_get, _linux_set
        if _linux_cmd() is None:
            raise BackgroundDesktopError(f"to {command} on a background desktop, install xclip or xsel")
        hwnd, environment = self._resolve(window), self._environment()
        if text:
            _linux_set(text[0], environment)
            self.press_key(hwnd, key)
            return {"window": hwnd, "key": key, "pasted": len(text[0]), "read_by": "unknown",
                    "clipboard": "the desktop's own"}
        before = _linux_get(environment)
        _linux_set("", environment)                     # so that whatever is there next is what the program copied
        self.press_key(hwnd, key)
        deadline = time.monotonic() + timeout
        while not (copied := _linux_get(environment)):
            if time.monotonic() >= deadline:
                _linux_set(before, environment)
                raise BackgroundDesktopTimeout(f"the program copied no text within {timeout:g} s of being told to")
            time.sleep(_COPY_POLL_S)
        return {"window": hwnd, "key": key, "text": copied, "clipboard": "the desktop's own"}

    # --- closing -----------------------------------------------------------

    def close(self) -> Dict[str, Any]:
        """End every program launched here (their process groups), then the display. Safe to call twice."""
        with self._lock:
            if self._closed:
                return {"desktop": self.name, "closed": True, "launched": 0, "released": True}
            self._closed = True
            launched = list(self._processes.values())
        for process in launched:
            _end_group(process)
            self._guardian.ended(process.pid)
        self._thread.stop()                             # a call held in the display returns once it is gone
        self._release()
        autocontrol_logger.info("background desktop %s closed", self.name)
        return {"desktop": self.name, "closed": True, "launched": len(launched), "released": True}

    def _release(self) -> None:
        server = getattr(self, "_server", None)
        if server is not None:
            _end_group(server)
        self._remove_profiles()
        self._states.close()
        self._controls_pages.close()
        shutil.rmtree(self._folder, ignore_errors=True)
        self._guardian.close()
        self._slot.release()

    def _chromium_profile(self) -> str:
        folder = super()._chromium_profile()
        self._guardian.folder(folder)
        return folder
