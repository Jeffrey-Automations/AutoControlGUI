"""The least height at which a page shows every part of itself, for the width it is given.

A vertical layout holding a word-wrapped label gives each of its parts a
minimum of that part's *preferred* height at the width. Short of the sum it
cuts the tallest first, down to one common height, whatever each part really
needs: in a window lower than the page, a card with three fields got the same
158 pixels as a card with a table, and its fields became slivers. The page
must therefore be tall enough for that common height to suit the neediest part.
"""
from typing import List, Tuple

from PySide6.QtWidgets import QBoxLayout, QLabel, QLayout, QLayoutItem, QWidget


def least_height(widget: QWidget, width: int) -> int:
    """Pixels ``widget`` needs at ``width`` so that nothing in it is squeezed below its own minimum."""
    floor = max(widget.minimumSizeHint().height(), widget.minimumHeight())
    if isinstance(widget, QLabel) and widget.wordWrap():
        return max(floor, widget.heightForWidth(width))
    layout = widget.layout()
    if isinstance(layout, QBoxLayout) and layout.direction() in (QBoxLayout.Direction.TopToBottom,
                                                                 QBoxLayout.Direction.BottomToTop):
        return min(max(floor, _column_height(layout, width)), max(widget.maximumHeight(), floor))
    return floor


def _column_height(layout: QBoxLayout, width: int) -> int:
    margins = layout.contentsMargins()
    inner = max(0, width - margins.left() - margins.right())
    parts = [_part(item, inner) for item in _shown(layout)]
    common = max((needs for needs, _wants in parts), default=0)
    gaps = max(0, layout.spacing()) * max(0, len(parts) - 1)
    return sum(max(needs, min(wants, common)) for needs, wants in parts) + gaps + margins.top() + margins.bottom()


def _shown(layout: QLayout) -> List[QLayoutItem]:
    items = (layout.itemAt(index) for index in range(layout.count()))
    return [item for item in items if item is not None and not item.isEmpty()]


def _part(item: QLayoutItem, width: int) -> Tuple[int, int]:
    """What a part really needs, and the minimum its layout will assume for it."""
    widget = item.widget()
    needs = item.minimumSize().height()          # a field of fixed height counts at its size hint
    if widget is not None:
        needs = max(needs, least_height(widget, width))
    return needs, max(needs, item.heightForWidth(width) if item.hasHeightForWidth() else needs)


__all__ = ["least_height"]
