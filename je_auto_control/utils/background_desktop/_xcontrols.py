"""The controls of a window on a session's Xvfb display, through AT-SPI.

The accessibility bus is the user's session's, shared by every application of the user, so only the
applications whose process belongs to a process group the session launched are read; the others are
never walked. Rectangles come in the coordinates of the window's picture: each control's position in
its window less the frame's own, since GTK 4 has no screen coordinates to give (it answers 0, 0) and
its frame may sit a few pixels inside the X window. ``set_text`` and ``invoke`` act through
AT-SPI's EditableText and Action interfaces, as UI Automation's patterns do on Windows.
"""
import os
import sys
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple, Type

from je_auto_control.utils.background_desktop._x11_names import role_name
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.dbus_client import DBusError

if sys.platform != "linux":
    raise ImportError("the Xvfb background desktop is Linux's")

#: The deepest a read goes, and the most controls it returns, whatever a caller asks.
MAX_DEPTH = 32
MAX_NODES = 2000
_STATE_ENABLED = 8
_STATE_SENSITIVE = 24                                # what GTK 4 sets instead of ENABLED
#: What an AT-SPI call can raise: the bus's answer, or the socket under it.
_ERRORS: Tuple[Type[BaseException], ...] = (DBusError, OSError)
_TEXT_ROLES = {"edit", "text"}
#: Roles tried first for set_text, and for invoke.
_TEXT_TARGETS = {"edit"}
_INVOKE_TARGETS = {"button", "check_box", "radio_button", "menu_item", "link", "list_item", "tab_item",
                   "tree_item", "combo_box", "toggle_button"}


def _connection() -> Any:
    from je_auto_control.utils.accessibility.backends.linux_backend import _AtspiConnection
    return _AtspiConnection()


def _launched(pid: int, groups: Set[int]) -> bool:
    try:
        return pid > 0 and os.getpgid(pid) in groups
    except OSError:
        return False                                    # the process is gone


def _frame(connection: Any, groups: Set[int], title: str) -> Optional[Tuple[str, str]]:
    """The accessible frame showing ``title`` among the session's applications (the first one when none
    is named so)."""
    fallback = None
    for application in connection.children(connection.root):
        if not _launched(connection.process_id(application[0]), groups):
            continue
        for frame in connection.children(application):
            if connection.property(frame, "Name") == title:
                return frame
            fallback = fallback or frame
    return fallback


def _walk(connection: Any, frame: Tuple[str, str], max_depth: int, max_nodes: int) -> Iterator[Tuple[Any, int]]:
    pending = [(frame, 0)]
    seen = 0
    while pending and seen < max_nodes:
        reference, depth = pending.pop()
        seen += 1
        yield reference, depth
        if depth < max_depth:
            try:
                pending.extend((child, depth + 1) for child in reversed(connection.children(reference)))
            except _ERRORS:
                continue                                # closed while it was read


def _offset(connection: Any, frame: Any) -> Tuple[int, int]:
    """Where the frame's own window coordinates start inside its picture."""
    from je_auto_control.utils.accessibility.backends.linux_backend import COORDS_WINDOW
    left, top, _width, _height = connection.extents(frame, COORDS_WINDOW)
    return left, top


def _rect(connection: Any, reference: Any, offset: Tuple[int, int]) -> Tuple[int, int, int, int]:
    from je_auto_control.utils.accessibility.backends.linux_backend import COORDS_WINDOW
    left, top, width, height = connection.extents(reference, COORDS_WINDOW)
    return left - offset[0], top - offset[1], width, height


def _describe(connection: Any, reference: Any, depth: int, offset: Tuple[int, int]) -> Dict[str, Any]:
    x, y, width, height = _rect(connection, reference, offset)
    role = role_name(connection.role_name(reference))
    return {"depth": depth, "role": role, "name": connection.property(reference, "Name") or "",
            "value": connection.text(reference) if role in _TEXT_ROLES else None, "automation_id": "",
            "enabled": bool(connection.state(reference) & (1 << _STATE_ENABLED | 1 << _STATE_SENSITIVE)),
            "rect": [x, y, width, height], "center": [x + width // 2, y + height // 2]}


def _bounded(max_depth: int, max_nodes: int) -> Tuple[int, int]:
    return min(max(0, max_depth), MAX_DEPTH), min(max(1, max_nodes), MAX_NODES)


def read_controls(groups: Set[int], title: str, max_depth: int, max_nodes: int) -> List[Dict[str, Any]]:
    """The window's controls, depth first, with rectangles in its picture's coordinates."""
    try:
        with _connection() as connection:
            frame = _frame(connection, groups, title)
            if frame is None:
                return []
            controls = []
            offset = _offset(connection, frame)
            for reference, depth in _walk(connection, frame, *_bounded(max_depth, max_nodes)):
                try:
                    controls.append(_describe(connection, reference, depth, offset))
                except _ERRORS:
                    continue
            return controls
    except _ERRORS as error:
        raise BackgroundDesktopError(f"the controls need AT-SPI (at-spi2-core on a D-Bus session): {error}") from error


def _under(connection: Any, frame: Any, point: Tuple[int, int], preferred: Set[str]) -> List[Any]:
    """The accessibles containing a point of the window's picture: those of a ``preferred`` role first, then
    the rest, smallest first in each. A button's own label is smaller than the button and answers an
    action by doing nothing (GTK 4), so size alone picks the wrong one."""
    found = []
    offset = _offset(connection, frame)
    for reference, _depth in _walk(connection, frame, MAX_DEPTH, MAX_NODES):
        try:
            left, top, width, height = _rect(connection, reference, offset)
            if width > 0 and height > 0 and left <= point[0] < left + width and top <= point[1] < top + height:
                rank = 0 if role_name(connection.role_name(reference)) in preferred else 1
                found.append((rank, width * height, reference))
        except _ERRORS:
            continue
    return [reference for _rank, _area, reference in sorted(found, key=lambda entry: entry[:2])]


def act_on_control(groups: Set[int], title: str, point: Tuple[int, int], text: Optional[str]) -> Dict[str, Any]:
    """Set the text of (``text`` given), or invoke, the innermost control at a point of the window's picture."""
    try:
        with _connection() as connection:
            frame = _frame(connection, groups, title)
            act: Callable[[Any], bool] = ((lambda reference: connection.set_text(reference, text)) if text is not None
                                          else (lambda reference: connection.do_action(reference, 0)))
            preferred = _TEXT_TARGETS if text is not None else _INVOKE_TARGETS
            for reference in _under(connection, frame, point, preferred) if frame is not None else []:
                try:
                    if act(reference):
                        return {"done": "set_text" if text is not None else "invoke",
                                **_describe(connection, reference, 0, _offset(connection, frame))}
                except _ERRORS:
                    continue                            # it lacks the interface: try the next one out
    except _ERRORS as error:
        raise BackgroundDesktopError(f"the controls need AT-SPI (at-spi2-core on a D-Bus session): {error}") from error
    wanted = "takes text" if text is not None else "can be invoked"
    raise BackgroundDesktopError(f"no control at {point} {wanted}")
