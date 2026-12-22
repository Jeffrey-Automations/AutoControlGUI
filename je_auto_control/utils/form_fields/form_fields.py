"""Associate form labels with their values and read checkbox state.

``ocr/structure`` recognises a label only if its text ends in ``:`` and pairs it with the
*immediately next* cell — it cannot handle a label sitting *above* its value, a two-column
key/value layout, right-aligned values, or any widget that isn't a text cell, and it has no
notion of checkbox / radio state at all. ``form_fields`` generalises this: it pairs each
label with the nearest aligned value in any of several *directions* (right, below), matches
free-standing widgets (checkboxes, radios, inputs) to their nearest label, and reads a
checkbox's checked state from its fill ratio.

The association is pure-stdlib over plain box dicts (fully unit-testable, no image); only
``checkbox_state`` touches pixels, isolated behind the shared ``visual_match`` gray loader so
tests can pass a synthetic array. Reuses ``table_grid_fill``'s box-bounds reader. Imports no
``PySide6``.
"""
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from je_auto_control.utils.table_grid_fill.table_grid_fill import _box_bounds

Box = Dict[str, Any]


def _overlap_1d(a0: int, a1: int, b0: int, b1: int) -> int:
    return max(0, min(a1, b1) - max(a0, b0))


def _right_value(label: Box, values: Sequence[Box], max_gap: int) -> Optional[Tuple[Box, int]]:
    """Nearest value to the right of ``label`` that shares a row, or ``None``."""
    _, top, right, bottom = _box_bounds(label)
    best: Optional[Tuple[Box, int]] = None
    for value in values:
        vl, vt, _, vb = _box_bounds(value)
        gap = vl - right
        if vl >= right and _overlap_1d(top, bottom, vt, vb) > 0 and 0 <= gap <= max_gap \
                and (best is None or gap < best[1]):
            best = (value, gap)
    return best


def _below_value(label: Box, values: Sequence[Box], max_gap: int) -> Optional[Tuple[Box, int]]:
    """Nearest value below ``label`` that shares a column, or ``None``."""
    left, _, right, bottom = _box_bounds(label)
    best: Optional[Tuple[Box, int]] = None
    for value in values:
        vl, vt, vr, _ = _box_bounds(value)
        gap = vt - bottom
        if vt >= bottom and _overlap_1d(left, right, vl, vr) > 0 and 0 <= gap <= max_gap \
                and (best is None or gap < best[1]):
            best = (value, gap)
    return best


_DIRECTIONS: Dict[str, Callable[[Box, Sequence[Box], int], Any]] = {
    "right": _right_value, "below": _below_value}


def _clean_label(box: Box) -> str:
    return str(box.get("text", "")).strip().rstrip(":").strip()


def _best_value(label: Box, values: Sequence[Box], directions: Sequence[str],
                max_gap: int) -> Optional[Tuple[Box, int, str]]:
    """Pick the nearest value across the requested directions, or ``None``."""
    best = None
    for direction in directions:
        candidate = _DIRECTIONS[direction](label, values, max_gap)
        if candidate is not None and (best is None or candidate[1] < best[1]):
            best = (candidate[0], candidate[1], direction)
    return best


def associate_fields(text_boxes: Sequence[Box], *,
                     directions: Sequence[str] = ("right", "below"),
                     max_gap: int = 150) -> List[Dict[str, Any]]:
    """Pair each ``label:`` box with its nearest aligned value box.

    Labels are boxes whose text ends in ``:``; every other box is a candidate value.
    Returns ``{label, value, direction, gap, label_box, value_box}`` per matched label.
    """
    labels = [b for b in text_boxes if str(b.get("text", "")).strip().endswith(":")]
    label_ids = {id(b) for b in labels}
    values = [b for b in text_boxes if id(b) not in label_ids]
    fields: List[Dict[str, Any]] = []
    for label in labels:
        best = _best_value(label, values, directions, int(max_gap))
        if best is not None:
            fields.append({"label": _clean_label(label),
                           "value": str(best[0].get("text", "")),
                           "direction": best[2], "gap": best[1],
                           "label_box": label, "value_box": best[0]})
    return fields


def match_labels_to_widgets(labels: Sequence[Box],
                            widgets: Sequence[Box]) -> List[Dict[str, Any]]:
    """Match each widget (checkbox / radio / input) to its nearest label by centre."""
    pairs: List[Dict[str, Any]] = []
    for widget in widgets:
        wl, wt, wr, wb = _box_bounds(widget)
        wcx, wcy = (wl + wr) // 2, (wt + wb) // 2
        best: Optional[Tuple[Box, int]] = None
        for label in labels:
            ll, lt, lr, lb = _box_bounds(label)
            dist = abs(wcx - (ll + lr) // 2) + abs(wcy - (lt + lb) // 2)
            if best is None or dist < best[1]:
                best = (label, dist)
        if best is not None:
            pairs.append({"widget": widget, "label": str(best[0].get("text", "")),
                          "distance": best[1]})
    return pairs


#: How far in the outline of a checkbox may reach, as a share of its side.
_OUTLINE_SHARE = 0.2
#: Grey levels a tick differs from its box by, and a filled box from the page.
_MARK_CONTRAST, _FILL_CONTRAST = 40, 72
_WHITE = 230


def checkbox_state(image: Any, box: Box, *, fill_threshold: float = 0.15) -> str:
    """Return ``"checked"`` / ``"unchecked"`` for the checkbox drawn in ``box``.

    Read inside the outline, against the box's own background, so the theme
    does not matter: a tick or dot is at least ``fill_threshold`` of the inside
    standing out from the rest of it, and a box filled with one colour counts
    as checked when that colour is not white and stands out from the page.
    """
    import numpy as np
    from je_auto_control.utils.visual_match.visual_match import _to_gray
    left, top, right, bottom = _box_bounds(box)
    gray = _to_gray(image)
    height, width = gray.shape[:2]
    # Clamped: a negative edge wrapped around (or emptied the slice), so a
    # checked box one pixel off the frame read "unchecked".
    left, right = max(0, left), min(width, right)
    top, bottom = max(0, top), min(height, bottom)
    patch = gray[top:bottom, left:right]
    if patch.size == 0:
        return "unchecked"
    inset_y, inset_x = (max(1, round(_OUTLINE_SHARE * side)) for side in patch.shape)
    inside = patch[inset_y:-inset_y, inset_x:-inset_x]
    if inside.size == 0:
        inside = patch
    ground = float(np.median(inside))
    marked = float(np.count_nonzero(np.abs(inside.astype(np.int16) - ground) > _MARK_CONTRAST)) / inside.size
    if marked >= float(fill_threshold):
        return "checked"
    around = np.concatenate([gray[max(0, top - 2):top, left:right].ravel(), gray[bottom:bottom + 2, left:right].ravel(),
                             gray[top:bottom, max(0, left - 2):left].ravel(),
                             gray[top:bottom, right:right + 2].ravel()])
    beside = float(np.median(around)) if around.size else 255.0
    # A white inside is an empty box, on a dark page as well.
    filled = ground < _WHITE and abs(ground - beside) > _FILL_CONTRAST
    return "checked" if filled else "unchecked"
