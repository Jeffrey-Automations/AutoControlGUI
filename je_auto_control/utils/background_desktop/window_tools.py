"""The window tools an agent or a managed task is given, bound to one background desktop and its program.

Whoever drives a program through these never reaches the user's desktop, nor any other session: the tools
look, read the controls, click, type, press keys, paste, copy, set text, invoke and wait, every one on the desktop they
were made for whatever ``session`` a call names, and aimed at the program's windows as one picture (see
:mod:`.program_view`): a point goes to the window shown there, keys to an open dialog or else the main
window. A window that is named must be one of the program's. Opening desktops, launching programs and every
other executor command are refused.
"""
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple

from je_auto_control.utils.background_desktop._wait import DEFAULT_WAIT_S
from je_auto_control.utils.background_desktop.desktop import CLIPBOARD_WAIT_S, DEFAULT_MAX_DEPTH, DEFAULT_MAX_NODES
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.background_desktop.program_view import ProgramView, rect_of

#: The executor commands that look at and drive a program's windows.
WINDOW_TOOLS: Tuple[str, ...] = (
    "AC_background_desktop_windows", "AC_background_desktop_capture", "AC_background_desktop_controls",
    "AC_background_desktop_click", "AC_background_desktop_type", "AC_background_desktop_key",
    "AC_background_desktop_set_text", "AC_background_desktop_invoke",
    "AC_background_desktop_paste", "AC_background_desktop_copy",
)
#: The command that waits for a window or a control's text.
WAIT_TOOL = "AC_background_desktop_wait"
#: What a bound tool fills in itself: the session always, the window unless a call names one.
_BOUND = ("session", "window")


class BackgroundTools:
    """Calls ``AC_background_desktop_*`` tools on one desktop, on its program's windows as one picture."""

    def __init__(self, view: ProgramView, tools: Sequence[str] = WINDOW_TOOLS) -> None:
        self._view = view
        self._desktop = view.desktop
        self._tools = tuple(tools)
        self._handlers: Dict[str, Callable[..., Any]] = {
            "AC_background_desktop_windows": self._windows,
            "AC_background_desktop_capture": self._capture,
            "AC_background_desktop_controls": self._controls,
            "AC_background_desktop_click": self._click,
            "AC_background_desktop_type": self._type,
            "AC_background_desktop_key": self._key,
            "AC_background_desktop_set_text": self._set_text,
            "AC_background_desktop_invoke": self._invoke,
            "AC_background_desktop_paste": self._paste,
            "AC_background_desktop_copy": self._copy,
            WAIT_TOOL: self._wait,
        }

    def __call__(self, name: str, arguments: Mapping[str, Any]) -> Any:
        """Run one tool call; the desktop is the run's own, whatever ``session`` says."""
        handler = self._handlers.get(str(name)) if name in self._tools else None
        if handler is None:
            raise BackgroundDesktopError(
                f"{name} is not a tool of this run; the agent may call only {', '.join(self._tools)}")
        call = {key: value for key, value in dict(arguments).items() if key != "session"}
        return handler(**call)

    def _named(self, window: Any) -> Optional[int]:
        """The window a call named (one of the program's), or None to use the program's picture."""
        return None if window in (None, "") else self._view.named(window)

    def _windows(self) -> Dict[str, Any]:
        windows = [dict(window) for window in self._view.windows()]
        frame = self._view.shown_frame()
        for window in windows:
            rect = rect_of(window)
            window["in_picture"] = [rect.left - frame.left, rect.top - frame.top, rect.width, rect.height]
        return {"windows": windows, "main": self._view.main.get("window")}

    def _capture(self, window: Any = None) -> Dict[str, Any]:
        named = self._named(window)
        if named is None:
            return self._view.picture().describe()
        return self._desktop.capture(named).describe()

    def _controls(self, window: Any = None, max_depth: Any = DEFAULT_MAX_DEPTH,
                  max_nodes: Any = DEFAULT_MAX_NODES) -> Dict[str, Any]:
        named = self._named(window)
        if named is None:
            return {"controls": self._view.controls(int(max_depth), int(max_nodes))}
        return {"controls": self._desktop.controls(named, int(max_depth), int(max_nodes))}

    def _at(self, act: Callable[..., Any], window: Any, x: Any, y: Any, *rest: Any) -> Any:
        """``act`` at a point: of the program's picture (the window shown there), or of a named window's own."""
        named = self._named(window)
        if named is None:
            return self._view.act_at(act, int(x), int(y), *rest)
        return act(named, int(x), int(y), *rest)

    def _click(self, x: Any, y: Any, window: Any = None, button: str = "left", double: Any = False) -> Any:
        return self._at(self._desktop.click, window, x, y, str(button), bool(double))

    def _type(self, text: str, window: Any = None) -> Any:
        named = self._named(window)
        return self._desktop.type_text(self._view.keyboard() if named is None else named, str(text))

    def _key(self, key: str, window: Any = None) -> Any:
        named = self._named(window)
        return self._desktop.press_key(self._view.keyboard() if named is None else named, str(key))

    def _paste(self, text: str, window: Any = None, key: str = "ctrl+v", timeout: Any = CLIPBOARD_WAIT_S) -> Any:
        named = self._named(window)
        return self._desktop.paste_text(self._view.keyboard() if named is None else named, str(text), str(key),
                                        float(timeout))

    def _copy(self, window: Any = None, key: str = "ctrl+c", timeout: Any = CLIPBOARD_WAIT_S) -> Any:
        named = self._named(window)
        return self._desktop.copy_text(self._view.keyboard() if named is None else named, str(key), float(timeout))

    def _set_text(self, x: Any, y: Any, text: str, window: Any = None) -> Any:
        return self._at(self._desktop.set_text, window, x, y, str(text))

    def _invoke(self, x: Any, y: Any, window: Any = None) -> Any:
        return self._at(self._desktop.invoke, window, x, y)

    def _wait(self, window: Any = None, gone: Any = False, control_text: Optional[str] = None,
              timeout: Any = DEFAULT_WAIT_S, poll: Any = 0.1) -> Any:
        """Wait on the session's own desktop, where only this program's windows open."""
        return self._desktop.wait_window(window, bool(gone), control_text, float(timeout), float(poll))


def bound_schema(schema: Mapping[str, Any]) -> Dict[str, Any]:
    """A window tool's argument schema as whoever drives a bound tool is shown it.

    ``session`` is left out, since the tool fills it in, and ``window`` may be: without one a point goes to
    the window shown there and keys to the open dialog or the main window.
    """
    trimmed = dict(schema)
    trimmed["properties"] = {name: spec for name, spec in (schema.get("properties") or {}).items()
                             if name != "session"}
    if "required" in schema:
        trimmed["required"] = [name for name in schema["required"] if name not in _BOUND]
    return trimmed


__all__ = ["BackgroundTools", "WAIT_TOOL", "WINDOW_TOOLS", "bound_schema"]
