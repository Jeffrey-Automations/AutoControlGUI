"""A page lower than its content scrolls instead of squeezing its cards' fields into slivers.

With a word-wrapped label on the page, Qt cuts the tallest parts to one
common height when there is too little room, below what some of them need.
"""
import os

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QTableWidget, QVBoxLayout, QWidget,
)

from je_auto_control.gui.adaptive.page_height import least_height  # noqa: E402
from je_auto_control.gui.adaptive.surfaces import Card  # noqa: E402
from je_auto_control.gui.workspace import PageScrollArea  # noqa: E402

_APP = QApplication.instance() or QApplication([])
_NOTE = "A note long enough to wrap onto a second and a third line in a page as narrow as this one is. " * 3


def _note():
    label = QLabel(_NOTE)
    label.setWordWrap(True)
    return label


def _page(tables=2, fields=6):
    """Cards with a wrapped note and a table, then one full of fields, which can shrink least."""
    page = QWidget()
    layout = QVBoxLayout(page)
    for _ in range(tables):
        layout.addWidget(Card().add(_note()).add(QTableWidget(0, 2)))
    card, edits = Card().add(_note()), [QLineEdit() for _ in range(fields)]
    for edit in edits:
        card.add(edit)
    layout.addWidget(card.add(QPlainTextEdit()))
    return page, edits


@pytest.fixture
def area():
    scroll = PageScrollArea()
    yield scroll
    scroll.deleteLater()


def _show(area, page, width, height):
    area.setWidget(page)
    area.resize(width, height)
    area.show()
    for _ in range(3):
        _APP.processEvents()


@pytest.mark.parametrize("width", [500, 900])
def test_fields_keep_their_height_in_a_low_window(area, width):
    page, edits = _page()
    _show(area, page, width, 300)
    assert page.height() > area.viewport().height()                       # it scrolls
    assert min(edit.height() - edit.minimumSizeHint().height() for edit in edits) >= 0
    notes = page.findChildren(QLabel)
    assert all(note.height() >= note.heightForWidth(note.width()) for note in notes if note.text() == _NOTE)


def test_a_page_that_fits_does_not_scroll(area):
    page, _edits = _page(tables=1, fields=1)
    needed = least_height(page, 900)
    _show(area, page, 900, needed + 40)
    assert page.height() == area.viewport().height()


def test_other_layouts_answer_with_their_own_minimum():
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.addWidget(QLineEdit())
    layout.addWidget(QLineEdit())
    assert least_height(row, 400) == row.minimumSizeHint().height()


def test_hidden_parts_take_no_room():
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.addWidget(QLineEdit())
    bare = least_height(page, 400)
    hidden = QPlainTextEdit()
    layout.addWidget(hidden)
    hidden.hide()
    assert least_height(page, 400) == bare
