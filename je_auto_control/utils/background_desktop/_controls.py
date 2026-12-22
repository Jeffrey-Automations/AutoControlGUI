"""The controls of a window on a background desktop, read through UI Automation.

What an agent reads when the picture says nothing: a Qt or Chromium window
answers UI Automation on a desktop the user is not looking at even where it
leaves ``PrintWindow`` blank. Runs on the desktop's own thread, which enters a
COM apartment for it.
"""
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple, Type

from je_auto_control.utils.background_desktop._worker import check_wanted
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

#: UI Automation control type ids and the names agents read them by.
CONTROL_TYPES: Dict[int, str] = {
    50000: "button", 50001: "calendar", 50002: "check_box", 50003: "combo_box", 50004: "edit",
    50005: "hyperlink", 50006: "image", 50007: "list_item", 50008: "list", 50009: "menu", 50010: "menu_bar",
    50011: "menu_item", 50012: "progress_bar", 50013: "radio_button", 50014: "scroll_bar", 50015: "slider",
    50016: "spinner", 50017: "status_bar", 50018: "tab", 50019: "tab_item", 50020: "text", 50021: "tool_bar",
    50022: "tool_tip", 50023: "tree", 50024: "tree_item", 50025: "custom", 50026: "group", 50027: "thumb",
    50028: "data_grid", 50029: "data_item", 50030: "document", 50031: "split_button", 50032: "window",
    50033: "pane", 50034: "header", 50035: "header_item", 50036: "table", 50037: "title_bar",
    50038: "separator",
}
_VALUE_PATTERN_ID = 10002
_TEXT_PATTERNS = ((_VALUE_PATTERN_ID, "IUIAutomationValuePattern"),)
#: What "invoke" does, in order of preference: press (Invoke), check (Toggle), choose (SelectionItem).
_INVOKE_PATTERNS = ((10000, "IUIAutomationInvokePattern"), (10015, "IUIAutomationTogglePattern"),
                    (10010, "IUIAutomationSelectionItemPattern"))
_INVOKE_METHODS = {"IUIAutomationInvokePattern": "Invoke", "IUIAutomationTogglePattern": "Toggle",
                   "IUIAutomationSelectionItemPattern": "Select"}
#: The deepest a read goes, and the most controls it returns, whatever a caller asks.
MAX_DEPTH = 32
MAX_NODES = 2000


def _value_of(element: Any, uia: Any, errors: Tuple[Type[BaseException], ...]) -> Optional[str]:
    try:
        pattern = element.GetCurrentPattern(_VALUE_PATTERN_ID)
        if not pattern:
            return None
        return str(pattern.QueryInterface(uia.IUIAutomationValuePattern).CurrentValue)
    except errors:
        return None


def _describe(element: Any, depth: int, origin: Tuple[int, int], uia: Any,
              errors: Tuple[Type[BaseException], ...]) -> Dict[str, Any]:
    bounds = element.CurrentBoundingRectangle
    x, y = bounds.left - origin[0], bounds.top - origin[1]
    width, height = bounds.right - bounds.left, bounds.bottom - bounds.top
    control_type = int(element.CurrentControlType or 0)
    password = bool(element.CurrentIsPassword)
    described = {"depth": depth, "role": CONTROL_TYPES.get(control_type, f"control_type_{control_type}"),
                 "name": element.CurrentName or "", "value": None if password else _value_of(element, uia, errors),
                 "automation_id": element.CurrentAutomationId or "", "enabled": bool(element.CurrentIsEnabled),
                 "rect": [x, y, width, height], "center": [x + width // 2, y + height // 2]}
    if password:                                    # said only of the few that are, and never what is in one
        described["password"] = True
    return described


def _automation() -> Tuple[Any, Any, Tuple[Type[BaseException], ...]]:
    """UI Automation for this thread, its module and what a read may raise; without comtypes there is none."""
    from je_auto_control.utils.accessibility.backends.windows_automation import (
        _create_automation, enter_apartment, import_comtypes_client,
    )
    from je_auto_control.utils.accessibility.backends.windows_reads import UIA_READ_ERRORS
    try:
        enter_apartment()
        client = import_comtypes_client()
        client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uia  # pylint: disable=import-error  # reason: made by GetModule
        return _create_automation(uia), uia, UIA_READ_ERRORS
    except ImportError as error:
        raise BackgroundDesktopError("reading a window's controls needs comtypes: "
                                     "pip install je_auto_control[accessibility]") from error
    except UIA_READ_ERRORS as error:
        raise BackgroundDesktopError(f"UI Automation is not available: {error!r}") from error


@contextmanager
def _reached(errors: Tuple[Type[BaseException], ...]) -> Iterator[None]:
    """A window UI Automation cannot reach (it closed, or its program is busy) is this module's own error.

    A COM error is no ``OSError`` and nothing a caller catches; one that got out ended the process of a
    managed task.
    """
    try:
        yield
    except errors as error:
        raise BackgroundDesktopError(f"UI Automation could not reach the window's controls: {error!r}") from error


def _walk(automation: Any, hwnd: int, max_depth: int, max_nodes: int,
          errors: Tuple[Type[BaseException], ...]) -> Iterator[Tuple[Any, int]]:
    """The window's elements depth first, with their depth; a control that closes mid-walk is left out."""
    from je_auto_control.utils.accessibility.backends.windows_query import _is_null
    walker = automation.ControlViewWalker
    pending = [(automation.ElementFromHandle(hwnd), 0)]
    seen = 0
    while pending and seen < max_nodes:
        element, depth = pending.pop()
        seen += 1
        yield element, depth
        if depth >= max_depth:
            continue
        try:
            children = []
            child = walker.GetFirstChildElement(element)
            while not _is_null(child):
                children.append((child, depth + 1))
                child = walker.GetNextSiblingElement(child)
        except errors:
            continue
        pending.extend(reversed(children))


def _bounded(max_depth: int, max_nodes: int) -> Tuple[int, int]:
    return min(max(0, max_depth), MAX_DEPTH), min(max(1, max_nodes), MAX_NODES)


def read_controls(hwnd: int, origin: Tuple[int, int], max_depth: int, max_nodes: int) -> List[Dict[str, Any]]:
    """The window's control tree, depth first, as flat records whose ``rect`` and ``center`` are in the
    coordinates of the window's picture (``origin`` is its top-left corner on the screen)."""
    automation, uia, errors = _automation()
    controls: List[Dict[str, Any]] = []
    with _reached(errors):
        for element, depth in _walk(automation, hwnd, *_bounded(max_depth, max_nodes), errors):
            try:
                controls.append(_describe(element, depth, origin, uia, errors))
            except errors:
                continue                # a control that closed mid-read is left out, not an error
    return controls


def _contains(element: Any, point: Tuple[int, int]) -> Optional[int]:
    """The element's area when it contains the screen point, else ``None``."""
    bounds = element.CurrentBoundingRectangle
    inside = bounds.left <= point[0] < bounds.right and bounds.top <= point[1] < bounds.bottom
    return (bounds.right - bounds.left) * (bounds.bottom - bounds.top) if inside else None


def _pattern(element: Any, pattern_id: int, interface: Any, errors: Tuple[Type[BaseException], ...]) -> Any:
    try:
        found = element.GetCurrentPattern(pattern_id)
        return found.QueryInterface(interface) if found else None
    except errors:
        return None


def _innermost_with(automation: Any, uia: Any, hwnd: int, point: Tuple[int, int], patterns: Sequence[Tuple[int, str]],
                    errors: Tuple[Type[BaseException], ...]) -> Optional[Tuple[Any, Any, str]]:
    """The smallest element under the point that offers one of ``patterns`` (id, interface name), in that order."""
    best: Optional[Tuple[int, Any, Any, str]] = None
    for element, _depth in _walk(automation, hwnd, MAX_DEPTH, MAX_NODES, errors):
        try:
            area = _contains(element, point)
            if area is None or (best is not None and area >= best[0]):
                continue
            for pattern_id, interface in patterns:
                pattern = _pattern(element, pattern_id, getattr(uia, interface), errors)
                if pattern is not None:
                    best = (area, element, pattern, interface)
                    break
        except errors:
            continue
    return None if best is None else best[1:]


def act_on_control(hwnd: int, origin: Tuple[int, int], point: Tuple[int, int], text: Optional[str]) -> Dict[str, Any]:
    """Set the text of (``text`` given), or invoke, the innermost control at a point of the window's picture.

    Through UI Automation patterns, not input: nothing is clicked or typed, so no program is activated and
    the keyboard focus stays where it is. A Chromium page, which takes posted key messages only while
    its window is focused, takes text this way.
    """
    automation, uia, errors = _automation()
    screen_point = (origin[0] + point[0], origin[1] + point[1])
    patterns = _TEXT_PATTERNS if text is not None else _INVOKE_PATTERNS
    with _reached(errors):
        found = _innermost_with(automation, uia, hwnd, screen_point, patterns, errors)
    if found is None:
        wanted = "takes text" if text is not None else "can be invoked, toggled or selected"
        raise BackgroundDesktopError(f"no control at {point} {wanted}")
    element, pattern, interface = found
    check_wanted()
    with _reached(errors):
        if text is not None:
            pattern.SetValue(text)
        else:
            getattr(pattern, _INVOKE_METHODS[interface])()
    done = "set_text" if text is not None else _INVOKE_METHODS[interface].lower()
    try:
        return {"done": done, **_describe(element, 0, origin, uia, errors)}
    except errors:                      # pressing it closed it: it was done, and there is nothing left to describe
        return {"done": done}
