"""Which window of a session a caller means: the frontmost titled one, a handle, or text of a title."""
from typing import Any, Dict, List

from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError


def _by_handle(windows: List[Dict[str, Any]], wanted: int) -> int:
    if any(entry["window"] == wanted for entry in windows):
        return wanted
    raise BackgroundDesktopError(f"window {wanted} is not a visible window of this background desktop")


def _by_title(windows: List[Dict[str, Any]], text: str) -> int:
    needle = text.casefold()
    for entry in windows:
        if needle in entry["title"].casefold():
            return int(entry["window"])
    raise BackgroundDesktopError(f"no window of this background desktop has a title containing {text!r}")


def choose_window(windows: List[Dict[str, Any]], window: Any) -> int:
    """The window a caller means: ``None`` the frontmost titled one, a handle that very window, text a title.

    Only a window that is on this desktop is ever chosen, so no input can be
    sent to a window of the user's own desktop through a handle passed in.
    """
    if not windows:
        raise BackgroundDesktopError("the background desktop shows no window yet")
    if window is None or window == "":
        titled = [entry for entry in windows if entry["title"]]
        return int((titled or windows)[0]["window"])
    if isinstance(window, int) or (isinstance(window, str) and window.isdigit()):
        return _by_handle(windows, int(window))
    return _by_title(windows, str(window))
