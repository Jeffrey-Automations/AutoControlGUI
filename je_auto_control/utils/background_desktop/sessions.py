"""Background desktops kept open between calls, by name: what the executor, MCP tools and GUI drive.

A JSON action, an MCP call and a GUI menu item each act in one step, so the
desktop they work on stays open here between them, named by the ``session``
that :func:`open_background_desktop` returned. Every desktop still open when
the interpreter ends is closed then, which kills what was launched on it.
"""
import atexit
import base64
import io
import itertools
import os
import threading
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

from je_auto_control.utils.background_desktop.desktop import (
    CLIPBOARD_WAIT_S, DEFAULT_MAX_DEPTH, DEFAULT_MAX_NODES, BackgroundDesktop,
)
from je_auto_control.utils.background_desktop._choose import choose_window
from je_auto_control.utils.background_desktop._wait import DEFAULT_WAIT_S
from je_auto_control.utils.background_desktop.errors import (
    BackgroundDesktopBusy, BackgroundDesktopError, BackgroundDesktopTimeout,
)
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.process_memory.located_probe import ProgramProbe, named_program_probe

#: How many background desktops one process may keep open; :mod:`._slots` counts the whole machine's.
MAX_SESSIONS = 8
#: How wide a glance's picture may be asked for, and how wide it is unless asked.
GLANCE_WIDTHS = (16, 1280)
GLANCE_WIDTH = 240

_sessions: Dict[str, BackgroundDesktop] = {}
#: Sessions being opened, by ticket: the name asked for, if one was. They count towards the limit.
_opening: Dict[int, Optional[str]] = {}
_tickets = itertools.count()
_lock = threading.Lock()


def _reserve(name: Optional[str]) -> int:
    """Take a place, and the name if one is asked for, before the desktop is made; the ticket holding them."""
    with _lock:
        if len(_sessions) + len(_opening) >= MAX_SESSIONS:
            raise BackgroundDesktopBusy(f"{MAX_SESSIONS} background desktops are open already; close one first")
        if name is not None and (name in _sessions or name in _opening.values()):
            raise BackgroundDesktopError(f"background desktop {name!r} is open already")
        ticket = next(_tickets)
        _opening[ticket] = name
    return ticket


def open_background_desktop(name: Optional[str] = None, mode: str = "hidden",
                            wake_display: bool = False) -> Dict[str, Any]:
    """Open a background desktop and keep it; ``session`` names it in every later call.

    ``mode="offscreen"`` is for applications that draw through the GPU (Qt, Chromium, games), which
    capture blank on a hidden desktop: see :mod:`~je_auto_control.utils.background_desktop.desktop`.
    """
    ticket = _reserve(name or None)
    try:
        desktop = BackgroundDesktop(name or None, mode, bool(wake_display))   # others' calls go on meanwhile
        with _lock:
            _sessions[desktop.name] = desktop
    finally:
        with _lock:
            del _opening[ticket]
    return {"session": desktop.name, "mode": desktop.mode}


def _session(session: str) -> BackgroundDesktop:
    with _lock:
        desktop = _sessions.get(str(session))
    if desktop is None:
        raise BackgroundDesktopError(f"no background desktop named {session!r} is open")
    return desktop


def close_background_desktop(session: str) -> Dict[str, Any]:
    """Close a background desktop, killing what was launched on it; one that fails to close stays listed."""
    return _close(_session(session))


def _close(desktop: BackgroundDesktop) -> Dict[str, Any]:
    result = desktop.close()
    with _lock:
        if _sessions.get(desktop.name) is desktop:
            del _sessions[desktop.name]
    return result


def close_all_background_desktops() -> int:
    """Close every open background desktop; how many there were.

    Each is closed whatever happens to another; one that fails stays listed, and the failures are raised
    together once all were tried.
    """
    with _lock:
        desktops = list(_sessions.values())
    failures = []
    for desktop in desktops:
        try:
            _close(desktop)
        except (AutoControlException, OSError) as error:
            failures.append(f"{desktop.name}: {error}")
    if failures:
        raise BackgroundDesktopError(f"could not close {len(failures)} of {len(desktops)} background desktops: "
                                     + "; ".join(failures))
    return len(desktops)


def list_background_desktops() -> List[Dict[str, Any]]:
    """The open background desktops, whether each is ready, busy or stuck, and the programs launched on it."""
    with _lock:
        desktops = list(_sessions.values())
    return [{"session": desktop.name, "mode": desktop.mode, "status": desktop.status,
             "processes": desktop.processes()}
            for desktop in desktops]


def session_open(session: str) -> bool:
    """Whether a background desktop of that name is open."""
    with _lock:
        return str(session) in _sessions


def background_glance(session: str, width: int = GLANCE_WIDTH) -> Dict[str, Any]:
    """What a background desktop is doing, with a small picture of its frontmost titled window; never waits long.

    ``status`` is ``ready``, ``busy`` (a call is running there, and is not waited for) or ``stuck`` (a program there
    holds a call that ran out of time, or its front window does not answer). ``png_base64`` is ``None`` unless the
    desktop is ready and shows a window. The picture is at most ``width`` pixels wide and high.
    """
    lowest, highest = GLANCE_WIDTHS
    if isinstance(width, bool) or not isinstance(width, int) or not lowest <= width <= highest:
        raise BackgroundDesktopError(f"width is from {lowest} to {highest} pixels, not {width!r}")
    desktop = _session(session)
    seen: Dict[str, Any] = {
        "session": desktop.name, "mode": desktop.mode, "status": desktop.status, "windows": None, "title": None,
        "running": sum(1 for entry in desktop.processes() if entry["running"]), "blank": None, "png_base64": None}
    if seen["status"] == "ready":
        seen.update(_front_window(desktop, width))
    return seen


def _front_window(desktop: BackgroundDesktop, width: int) -> Dict[str, Any]:
    """How many windows a session shows, and the title and picture of the front one."""
    windows = desktop.windows()
    if not windows:
        return {"windows": 0}
    front = choose_window(windows, None)
    seen = {"windows": len(windows), "title": next(entry["title"] for entry in windows if entry["window"] == front)}
    if not desktop.answers(front):                      # its picture would hold the desktop's thread up
        return {**seen, "status": "stuck"}
    capture = desktop.capture(front)
    capture.image.thumbnail((width, width))
    return {**seen, "blank": capture.blank, "png_base64": _png_base64(capture.image)}


def _png_base64(image: Any) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def background_launch(session: str, argv: Sequence[Any], working_directory: Optional[str] = None,
                      chromium: bool = False, electron: bool = False, unmodified: bool = False) -> Dict[str, Any]:
    """Start a program on a background desktop (argv list, no shell); ``chromium`` (a Chromium browser) or
    ``electron`` (an Electron app) drives it through DevTools. ``unmodified`` loads no library into it, which
    a program probe requires; what it draws with the GPU then has no picture on a hidden desktop."""
    return _session(session).launch(argv, working_directory, chromium, electron, unmodified)


def background_windows(session: str) -> List[Dict[str, Any]]:
    """The visible windows of a background desktop, front to back."""
    return _session(session).windows()


def background_wait(session: str, window: Any = None, gone: bool = False, control_text: Optional[str] = None,
                    timeout: float = DEFAULT_WAIT_S, poll: float = 0.1) -> Dict[str, Any]:
    """Wait until a window shows and answers (``gone``: no longer shows), or one of its controls holds
    ``control_text``; what was found, or :class:`BackgroundDesktopTimeout` after ``timeout`` seconds."""
    return _session(session).wait_window(window, gone, control_text, timeout, poll)


def background_state(session: str, expect: Optional[Mapping[str, Any]] = None, timeout: float = DEFAULT_WAIT_S,
                     poll: float = 0.1, program: Optional[int] = None,
                     probe: Optional[Union[str, ProgramProbe]] = None) -> Dict[str, Any]:
    """The state a launched program publishes about itself (:func:`~je_auto_control.publish_state`).

    ``expect`` (``{"screen": "map"}``) waits until those fields hold exactly those values, for at most
    ``timeout`` seconds; an empty one waits for the first state. ``program`` is the pid its launch
    returned, for when several here publish. Returns ``{"schema", "version", "revision", "program", "fields"}``;
    ``revision`` grows with every change.

    ``probe`` (Windows) reads the fields from the memory of a program that publishes none and was launched
    with ``unmodified``: a :class:`~je_auto_control.ProgramProbe`, or the name of a file in the probe folder.
    ``revision`` is then ``None``: the fields may be of different moments, so they are no proof that
    something is done.
    """
    if expect is not None and not isinstance(expect, Mapping):
        raise BackgroundDesktopError("expect is an object of state fields and the values to wait for")
    described = named_program_probe(probe) if isinstance(probe, str) else probe
    return _session(session).state(expect, timeout, poll, program, described).to_dict()


def background_control(session: str, fields: Mapping[str, Any], program: Optional[int] = None,
                       schema: str = "control", version: int = 1) -> Dict[str, Any]:
    """Write a command to a program launched here that reads its control page (:func:`~je_auto_control.read_control`).

    ``fields`` are the named values in force (``{"speed": 5, "paused": true}``): 1 to 64 text, whole-number,
    truth or null values, written as one delivery. ``program`` is the pid a launch returned, for when several
    run here; ``schema`` and ``version`` name the contract the program checks. The program keeps only the
    fields it allowed and decides what to do; its own memory is never touched, and a program that does not
    read its page is unaffected. Returns ``{"program", "schema", "version", "revision", "fields"}``: a program
    that publishes the last ``revision`` it applied answers this very write (:func:`background_state`).
    """
    if not isinstance(fields, Mapping):
        raise BackgroundDesktopError("fields is an object of the named values to put in force")
    return _session(session).control(fields, program, schema, version)


def background_capture(session: str, window: Any = None, file_path: Optional[str] = None,
                       include_image: bool = False) -> Dict[str, Any]:
    """Capture one window; optionally save it as a PNG and/or return it base64-encoded (``png_base64``).

    ``blank`` is true when the window did not paint for the capture, as Qt
    and Chromium windows do not on a hidden desktop: read its controls, or
    open the desktop with ``mode="offscreen"``.
    """
    desktop = _session(session)
    capture = desktop.capture(window)
    result = capture.describe()
    if desktop.mode == "offscreen":
        result["screen"] = desktop.screen_state()
    if file_path:
        saved = os.path.realpath(os.fspath(file_path))
        if not os.path.isdir(os.path.dirname(saved) or "."):
            raise BackgroundDesktopError(f"directory does not exist: {os.path.dirname(saved)}")
        capture.image.save(saved, format="PNG")
        result["file_path"] = saved
    if include_image:
        result["png_base64"] = _png_base64(capture.image)
    return result


def background_click(session: str, window: Any, x: int, y: int, button: str = "left",
                     double: bool = False) -> Dict[str, Any]:
    """Click at (``x``, ``y``) of a window's captured picture."""
    return _session(session).click(window, x, y, button, double)


def background_type(session: str, window: Any, text: str) -> Dict[str, Any]:
    """Type text into a window's focused control."""
    return _session(session).type_text(window, text)


def background_press_key(session: str, window: Any, key: str) -> Dict[str, Any]:
    """Press one named key in a window's focused control."""
    return _session(session).press_key(window, key)


def background_paste(session: str, window: Any, text: str, key: str = "ctrl+v",
                     timeout: float = CLIPBOARD_WAIT_S) -> Dict[str, Any]:
    """Paste text into a window's focused control by ``key``, and give the user their own clipboard back."""
    return _session(session).paste_text(window, text, key, timeout)


def background_copy(session: str, window: Any = None, key: str = "ctrl+c",
                    timeout: float = CLIPBOARD_WAIT_S) -> Dict[str, Any]:
    """The ``text`` a program copies when ``key`` is pressed; the user is given their own clipboard back."""
    return _session(session).copy_text(window, key, timeout)


def background_set_text(session: str, window: Any, x: int, y: int, text: str) -> Dict[str, Any]:
    """Set the text of the control at (x, y) of a window's picture, through UI Automation."""
    return _session(session).set_text(window, x, y, text)


def background_invoke(session: str, window: Any, x: int, y: int) -> Dict[str, Any]:
    """Press, flip or choose the control at (x, y) of a window's picture, through UI Automation."""
    return _session(session).invoke(window, x, y)


def background_controls(session: str, window: Any = None, max_depth: int = DEFAULT_MAX_DEPTH,
                        max_nodes: int = DEFAULT_MAX_NODES) -> List[Dict[str, Any]]:
    """A window's controls (role, name, value, rectangle in its picture) through UI Automation."""
    return _session(session).controls(window, max_depth, max_nodes)


atexit.register(close_all_background_desktops)

__all__ = [
    "BackgroundDesktopError", "BackgroundDesktopTimeout", "MAX_SESSIONS", "background_capture", "background_click",
    "background_controls", "background_copy", "background_invoke", "background_launch", "background_paste",
    "background_press_key", "background_set_text",
    "background_type", "background_wait", "background_windows", "close_all_background_desktops",
    "close_background_desktop", "list_background_desktops", "open_background_desktop",
]
