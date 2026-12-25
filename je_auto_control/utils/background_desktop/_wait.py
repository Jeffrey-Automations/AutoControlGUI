"""Wait for a window of a background desktop, or for text in one of its controls, instead of guessing seconds.

A script that launches a program and sleeps fails whenever the machine is busier than the sleep allowed
for: four programs started at once came up more than a second and a half apart. A window counts as there
once its program also answers messages, so the click or the text sent next is handled and not lost.
"""
import time
from typing import Any, Dict, List, Optional, Union

from je_auto_control.utils.background_desktop._choose import choose_window
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.executor.run_control import pause
from je_auto_control.utils.timeouts import clamp_poll_interval, deadline_after

DEFAULT_WAIT_S = 10.0


def _matching(windows: List[Dict[str, Any]], window: Any) -> Optional[Dict[str, Any]]:
    """The window a caller means among those showing now, if it is there."""
    try:
        chosen = choose_window(windows, window)
    except BackgroundDesktopError:
        return None
    return next(entry for entry in windows if entry["window"] == chosen)


def _holding(controls: List[Dict[str, Any]], text: str) -> Optional[Dict[str, Any]]:
    """The first control whose name or value contains ``text``, in any case."""
    needle = text.casefold()
    for control in controls:
        if any(needle in str(control.get(part) or "").casefold() for part in ("name", "value")):
            return control
    return None


class _Look:
    """One look at the desktop: the window, the control asked for, and whether that is what is waited for."""

    def __init__(self, desktop: Any, window: Any, gone: bool, control_text: Optional[str]) -> None:
        self.windows = desktop.windows()
        self.window = _matching(self.windows, window)
        self.control: Optional[Dict[str, Any]] = None
        self.answered = True
        handle = None if self.window is None else self.window["window"]
        if gone and control_text is None:
            self.met = handle is None
            return
        if handle is None:
            self.met = gone
            return
        self.answered = bool(desktop.answers(handle))
        if not self.answered:                       # its controls would hold the desktop's thread up
            self.met = False
            return
        if control_text is not None:
            self.control = _holding(desktop.controls(handle), control_text)
        self.met = (self.control is None) if gone else (control_text is None or self.control is not None)


def _still_there(entry: Dict[str, Any]) -> str:
    code = entry.get("exit_code")
    return f"pid {entry['pid']} " + ("still runs" if entry.get("running") else f"ended with exit code {code}")


def _looked(desktop: Any, window: Any, gone: bool, text: Optional[str]) -> Union[_Look, BackgroundDesktopError]:
    """A look, or why there was none: a window that closes while it is read is looked for again."""
    try:
        return _Look(desktop, window, gone, text)
    except BackgroundDesktopTimeout:
        raise
    except BackgroundDesktopError as error:
        if desktop.closed:
            raise
        return error


def _missed(desktop: Any, look: Union[_Look, BackgroundDesktopError], wanted: str, timeout: float) -> str:
    """What a wait that ran out says: what was wanted, what was showing, and how the programs are."""
    text = f"background desktop {desktop.name}: {wanted} not met within {timeout:g} s"
    if isinstance(look, BackgroundDesktopError):
        text += f"; {look}"
    else:
        text += f"; showing {[entry['title'] for entry in look.windows]}"
        if not look.answered:
            text += "; the window is there but its program does not answer"
    programs = ", ".join(_still_there(entry) for entry in desktop.processes())
    return f"{text}; {programs}" if programs else text


def wait_for_window(desktop: Any, window: Any = None, gone: bool = False, control_text: Optional[str] = None,
                    timeout: float = DEFAULT_WAIT_S, poll: float = 0.1) -> Dict[str, Any]:
    """Wait until a window shows and its program answers, or, with ``gone``, until it no longer shows.

    ``window`` is a handle, text its title contains, or ``None`` for any window. ``control_text`` waits for a
    control of that window whose name or value contains it instead (with ``gone``: until none does, or the
    window is gone). Returns ``{"waited", "window", "control"}``; raises :class:`BackgroundDesktopTimeout`
    after ``timeout`` seconds, saying what was showing and how the launched programs are.
    """
    text = None if control_text in (None, "") else str(control_text)
    poll = clamp_poll_interval(poll)
    started = time.monotonic()
    deadline = deadline_after(started, timeout)
    while True:
        look = _looked(desktop, window, bool(gone), text)
        if isinstance(look, _Look) and look.met:
            return {"waited": round(time.monotonic() - started, 3), "window": None if gone else look.window,
                    "control": look.control}
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            wanted = f"window {window!r}" if window not in (None, "") else "any window"
            if text is not None:
                wanted += f" with a control holding {text!r}"
            raise BackgroundDesktopTimeout(_missed(desktop, look, wanted + (" gone" if gone else ""), float(timeout)))
        pause(min(poll, remaining), time.sleep)
