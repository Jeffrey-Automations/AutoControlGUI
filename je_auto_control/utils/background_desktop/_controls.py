"""The controls of a window on a background desktop, read through UI Automation.

What an agent reads when the picture says nothing: a Qt or Chromium window
answers UI Automation on a desktop the user is not looking at even where it
leaves ``PrintWindow`` blank. Runs on the desktop's own thread, which enters a
COM apartment for it.
"""
from typing import Any, Dict, List, Optional, Tuple, Type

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
    return {"depth": depth, "role": CONTROL_TYPES.get(control_type, f"control_type_{control_type}"),
            "name": element.CurrentName or "", "value": _value_of(element, uia, errors),
            "automation_id": element.CurrentAutomationId or "", "enabled": bool(element.CurrentIsEnabled),
            "rect": [x, y, width, height], "center": [x + width // 2, y + height // 2]}


def _automation() -> Tuple[Any, Any, Tuple[Type[BaseException], ...]]:
    from je_auto_control.utils.accessibility.backends.windows_automation import (
        _create_automation, enter_apartment, import_comtypes_client,
    )
    from je_auto_control.utils.accessibility.backends.windows_reads import UIA_READ_ERRORS
    enter_apartment()
    client = import_comtypes_client()
    client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as uia  # pylint: disable=import-error  # reason: made by GetModule
    return _create_automation(uia), uia, UIA_READ_ERRORS


def read_controls(hwnd: int, origin: Tuple[int, int], max_depth: int, max_nodes: int) -> List[Dict[str, Any]]:
    """The window's control tree, depth first, as flat records whose ``rect`` and ``center`` are in the
    coordinates of the window's picture (``origin`` is its top-left corner on the screen)."""
    from je_auto_control.utils.accessibility.backends.windows_query import _is_null
    automation, uia, errors = _automation()
    max_depth, max_nodes = min(max(0, max_depth), MAX_DEPTH), min(max(1, max_nodes), MAX_NODES)
    walker = automation.ControlViewWalker
    controls: List[Dict[str, Any]] = []
    pending = [(automation.ElementFromHandle(hwnd), 0)]
    while pending and len(controls) < max_nodes:
        element, depth = pending.pop()
        try:
            controls.append(_describe(element, depth, origin, uia, errors))
            if depth >= max_depth:
                continue
            children = []
            child = walker.GetFirstChildElement(element)
            while not _is_null(child):
                children.append((child, depth + 1))
                child = walker.GetNextSiblingElement(child)
        except errors:
            continue                    # a control that closed mid-read is left out, not an error
        pending.extend(reversed(children))
    return controls
