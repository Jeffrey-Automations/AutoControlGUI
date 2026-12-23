"""The ``AC_background_desktop_*`` executor commands: JSON arguments in, JSON-friendly results out."""
import json
from typing import Any, Callable, Dict, List, Optional

from je_auto_control.utils.background_desktop import sessions
from je_auto_control.utils.background_desktop._wait import DEFAULT_WAIT_S
from je_auto_control.utils.background_desktop.desktop import CLIPBOARD_WAIT_S, DEFAULT_MAX_DEPTH, DEFAULT_MAX_NODES
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.executor.flags import as_bool


def _argv(argv: Any) -> List[str]:
    if isinstance(argv, str):
        raise BackgroundDesktopError("argv is a list of strings, not one command line")
    return [str(part) for part in argv or []]


def _parsed(value: Any, name: str) -> Any:
    """A list or object the visual builder hands over as JSON text; anything else as it is."""
    if not isinstance(value, str) or value.lstrip()[:1] not in ("[", "{"):
        return value
    try:
        return json.loads(value)
    except ValueError as error:
        raise BackgroundDesktopError(f"{name} is not valid JSON: {error}") from error


def ac_open(name: Optional[str] = None, mode: str = "hidden", wake_display: Any = False) -> Dict[str, Any]:
    """``AC_background_desktop_open``: open a background desktop (``hidden`` or ``offscreen``); returns its
    ``session``."""
    return sessions.open_background_desktop(name, str(mode), bool(wake_display))


def ac_close(session: str) -> Dict[str, Any]:
    """``AC_background_desktop_close``: close it, killing what was launched there."""
    return sessions.close_background_desktop(session)


def ac_list() -> Dict[str, Any]:
    """``AC_background_desktop_list``: the open background desktops."""
    return {"desktops": sessions.list_background_desktops()}


def ac_glance(session: str, width: Any = sessions.GLANCE_WIDTH) -> Dict[str, Any]:
    """``AC_background_desktop_glance``: what a desktop is doing, with a small picture; never waits its turn."""
    return sessions.background_glance(session, int(width))


def ac_batch(actions: Any, rows: Any, max_parallel: Any = 4, mode: str = "hidden",
             record_path: Optional[str] = None, only_failed: Any = False) -> Dict[str, Any]:
    """``AC_background_desktop_batch``: run ``actions`` for every row, each on a desktop of its own."""
    from je_auto_control.utils.background_desktop.batch import run_background_batch
    return run_background_batch(_parsed(actions, "actions"), _parsed(rows, "rows"), int(max_parallel), str(mode),
                                record_path or None, as_bool(only_failed)).to_dict()


def ac_launch(session: str, argv: Any, working_directory: Optional[str] = None,
              chromium: Any = False, electron: Any = False, unmodified: Any = False) -> Dict[str, Any]:
    """``AC_background_desktop_launch``: start a program there (argv list, no shell); ``unmodified`` loads no
    library into it, as reading it by probe requires."""
    return sessions.background_launch(session, _argv(argv), working_directory, bool(chromium), bool(electron),
                                      bool(unmodified))


def ac_windows(session: str) -> Dict[str, Any]:
    """``AC_background_desktop_windows``: its visible windows, front to back."""
    return {"windows": sessions.background_windows(session)}


def ac_wait(session: str, window: Any = None, gone: Any = False, control_text: Optional[str] = None,
            timeout: Any = DEFAULT_WAIT_S, poll: Any = 0.1) -> Dict[str, Any]:
    """``AC_background_desktop_wait``: wait until a window shows (``gone``: no longer shows), or one of its
    controls holds ``control_text``."""
    return sessions.background_wait(session, window, bool(gone), control_text, float(timeout), float(poll))


def ac_state(session: str, expect: Any = None, timeout: Any = DEFAULT_WAIT_S, poll: Any = 0.1,
             program: Any = None, probe: Any = None) -> Dict[str, Any]:
    """``AC_background_desktop_state``: the state a program launched there publishes about itself; ``expect``
    waits until those fields hold those values, and an empty one for the first state. ``probe`` names a file
    of the probe folder that says where a program that publishes none keeps its fields."""
    return sessions.background_state(session, None if expect == "" else expect, float(timeout), float(poll),
                                     None if program in (None, "") else int(program),
                                     None if probe in (None, "") else str(probe))


def ac_control(session: str, fields: Any, program: Any = None, schema: Any = "control",
               version: Any = 1) -> Dict[str, Any]:
    """``AC_background_desktop_control``: write a command to a program launched there that reads its control
    page. ``fields`` are the named values in force; the program keeps only those it allowed and its own
    memory is never touched. ``program`` names one of several here; ``schema`` and ``version`` name the
    contract the program checks."""
    return sessions.background_control(session, fields, None if program in (None, "") else int(program),
                                       str(schema), int(version))


def ac_capture(session: str, window: Any = None, file_path: Optional[str] = None,
               include_image: Any = False) -> Dict[str, Any]:
    """``AC_background_desktop_capture``: one window's picture, saved and/or base64-encoded."""
    return sessions.background_capture(session, window, file_path, bool(include_image))


def ac_click(session: str, x: Any, y: Any, window: Any = None, button: str = "left",
             double: Any = False) -> Dict[str, Any]:
    """``AC_background_desktop_click``: click at (x, y) of a window's picture."""
    return sessions.background_click(session, window, int(x), int(y), str(button), bool(double))


def ac_type(session: str, text: str, window: Any = None) -> Dict[str, Any]:
    """``AC_background_desktop_type``: type text into a window's focused control."""
    return sessions.background_type(session, window, str(text))


def ac_key(session: str, key: str, window: Any = None) -> Dict[str, Any]:
    """``AC_background_desktop_key``: press one named key or chord (``ctrl+s``) in a window's focused control."""
    return sessions.background_press_key(session, window, str(key))


def ac_paste(session: str, text: str, window: Any = None, key: str = "ctrl+v",
             timeout: Any = CLIPBOARD_WAIT_S) -> Dict[str, Any]:
    """``AC_background_desktop_paste``: paste text into a window's focused control; the user keeps their clipboard."""
    return sessions.background_paste(session, window, str(text), str(key), float(timeout))


def ac_copy(session: str, window: Any = None, key: str = "ctrl+c", timeout: Any = CLIPBOARD_WAIT_S) -> Dict[str, Any]:
    """``AC_background_desktop_copy``: the text a window's program copies; the user keeps their clipboard."""
    return sessions.background_copy(session, window, str(key), float(timeout))


def ac_set_text(session: str, x: Any, y: Any, text: str, window: Any = None) -> Dict[str, Any]:
    """``AC_background_desktop_set_text``: set a control's text at (x, y) through UI Automation."""
    return sessions.background_set_text(session, window, int(x), int(y), str(text))


def ac_invoke(session: str, x: Any, y: Any, window: Any = None) -> Dict[str, Any]:
    """``AC_background_desktop_invoke``: press, flip or choose the control at (x, y) through UI Automation."""
    return sessions.background_invoke(session, window, int(x), int(y))


def ac_controls(session: str, window: Any = None, max_depth: Any = DEFAULT_MAX_DEPTH,
                max_nodes: Any = DEFAULT_MAX_NODES) -> Dict[str, Any]:
    """``AC_background_desktop_controls``: a window's controls through UI Automation."""
    return {"controls": sessions.background_controls(session, window, int(max_depth), int(max_nodes))}


def executor_handlers() -> Dict[str, Callable[..., Any]]:
    """Every ``AC_background_desktop_*`` command and its handler."""
    return {
        "AC_background_desktop_open": ac_open,
        "AC_background_desktop_close": ac_close,
        "AC_background_desktop_list": ac_list,
        "AC_background_desktop_glance": ac_glance,
        "AC_background_desktop_batch": ac_batch,
        "AC_background_desktop_launch": ac_launch,
        "AC_background_desktop_windows": ac_windows,
        "AC_background_desktop_wait": ac_wait,
        "AC_background_desktop_state": ac_state,
        "AC_background_desktop_control": ac_control,
        "AC_background_desktop_capture": ac_capture,
        "AC_background_desktop_click": ac_click,
        "AC_background_desktop_type": ac_type,
        "AC_background_desktop_key": ac_key,
        "AC_background_desktop_paste": ac_paste,
        "AC_background_desktop_copy": ac_copy,
        "AC_background_desktop_controls": ac_controls,
        "AC_background_desktop_set_text": ac_set_text,
        "AC_background_desktop_invoke": ac_invoke,
    }
