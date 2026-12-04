"""Background desktops kept open between calls, by name: what the executor, MCP tools and GUI drive.

A JSON action, an MCP call and a GUI menu item each act in one step, so the
desktop they work on stays open here between them, named by the ``session``
that :func:`open_background_desktop` returned. Every desktop still open when
the interpreter ends is closed then, which kills what was launched on it.
"""
import atexit
import base64
import io
import os
import threading
from typing import Any, Dict, List, Optional, Sequence

from je_auto_control.utils.background_desktop.desktop import (
    DEFAULT_MAX_DEPTH, DEFAULT_MAX_NODES, BackgroundDesktop,
)
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

#: How many background desktops may be open at once.
MAX_SESSIONS = 8

_sessions: Dict[str, BackgroundDesktop] = {}
_lock = threading.Lock()


def open_background_desktop(name: Optional[str] = None) -> Dict[str, Any]:
    """Open a background desktop and keep it; ``session`` names it in every later call."""
    with _lock:
        if len(_sessions) >= MAX_SESSIONS:
            raise BackgroundDesktopError(f"{MAX_SESSIONS} background desktops are open already; close one first")
        if name and name in _sessions:
            raise BackgroundDesktopError(f"background desktop {name!r} is open already")
        desktop = BackgroundDesktop(name or None)
        _sessions[desktop.name] = desktop
    return {"session": desktop.name}


def _session(session: str) -> BackgroundDesktop:
    with _lock:
        desktop = _sessions.get(str(session))
    if desktop is None:
        raise BackgroundDesktopError(f"no background desktop named {session!r} is open")
    return desktop


def close_background_desktop(session: str) -> Dict[str, Any]:
    """Close a background desktop, killing what was launched on it."""
    with _lock:
        desktop = _sessions.pop(str(session), None)
    if desktop is None:
        raise BackgroundDesktopError(f"no background desktop named {session!r} is open")
    return desktop.close()


def close_all_background_desktops() -> int:
    """Close every open background desktop; how many there were."""
    with _lock:
        desktops = list(_sessions.values())
        _sessions.clear()
    for desktop in desktops:
        desktop.close()
    return len(desktops)


def list_background_desktops() -> List[Dict[str, Any]]:
    """The open background desktops and the programs launched on each."""
    with _lock:
        desktops = list(_sessions.values())
    return [{"session": desktop.name, "processes": desktop.processes()} for desktop in desktops]


def background_launch(session: str, argv: Sequence[Any],
                      working_directory: Optional[str] = None) -> Dict[str, Any]:
    """Start a program on a background desktop (argv list, no shell)."""
    return _session(session).launch(argv, working_directory)


def background_windows(session: str) -> List[Dict[str, Any]]:
    """The visible windows of a background desktop, front to back."""
    return _session(session).windows()


def background_capture(session: str, window: Any = None, file_path: Optional[str] = None,
                       include_image: bool = False) -> Dict[str, Any]:
    """Capture one window; optionally save it as a PNG and/or return it base64-encoded (``png_base64``).

    ``blank`` is true when the window did not paint for the capture, as Qt
    and Chromium windows do not on a background desktop: read its controls.
    """
    capture = _session(session).capture(window)
    result = capture.describe()
    if file_path:
        saved = os.path.realpath(os.fspath(file_path))
        if not os.path.isdir(os.path.dirname(saved) or "."):
            raise BackgroundDesktopError(f"directory does not exist: {os.path.dirname(saved)}")
        capture.image.save(saved, format="PNG")
        result["file_path"] = saved
    if include_image:
        buffer = io.BytesIO()
        capture.image.save(buffer, format="PNG")
        result["png_base64"] = base64.b64encode(buffer.getvalue()).decode("ascii")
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


def background_controls(session: str, window: Any = None, max_depth: int = DEFAULT_MAX_DEPTH,
                        max_nodes: int = DEFAULT_MAX_NODES) -> List[Dict[str, Any]]:
    """A window's controls (role, name, value, rectangle in its picture) through UI Automation."""
    return _session(session).controls(window, max_depth, max_nodes)


atexit.register(close_all_background_desktops)
