"""What every page's fields get once, when the page is put in the window.

A command that only fills a field (*Browse*) becomes an icon inside that field,
where it says by itself what it fills. A number is not given a line's width,
and a result area says what will appear in it.
"""
import re
from typing import Any, Callable, Iterable, Mapping, Optional, Tuple

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QAction, QDoubleValidator, QIntValidator
from PySide6.QtWidgets import (
    QAbstractSpinBox, QBoxLayout, QHBoxLayout, QLayout, QLineEdit, QPlainTextEdit, QSizePolicy, QTableView,
    QTextEdit, QWidget,
)

from je_auto_control.gui.adaptive.command_bar import COMMAND_KEY
from je_auto_control.gui.adaptive.flow_layout import FlowLayout
from je_auto_control.gui.adaptive.glyphs import glyph_icon
from je_auto_control.gui.adaptive.surfaces import ROLE, set_role
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper

#: Widest a field that only ever holds a number becomes, in pixels.
NUMBER_WIDTH = 160
_DRESSED = "acFieldDressed"
_HINTED = "acResultHint"
_NUMBER = re.compile(r"-?[0-9]+([.][0-9]+)?")
_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
#: Commands that point at the screen instead of at a file.
_ON_SCREEN = ("region", "crop")


class _FieldCommand(QAction):
    """The icon at the end of a field; it follows the field's text colour through a theme switch."""

    def __init__(self, field: QLineEdit, key: str, handler: Callable[[], Any]) -> None:
        super().__init__(field)
        self._field = field
        self._glyph = "find" if any(word in key for word in _ON_SCREEN) else "folder"
        self._colour = ""
        self.setProperty(COMMAND_KEY, key)
        self.triggered.connect(handler)
        field.addAction(self, QLineEdit.ActionPosition.TrailingPosition)
        field.installEventFilter(self)
        self.redraw()
        self.retranslate()

    def retranslate(self) -> None:
        """Name the command in the active language."""
        key = str(self.property(COMMAND_KEY))
        self.setText(language_wrapper.translate(key, key))
        self.setToolTip(self.text())

    def redraw(self) -> None:
        """Draw the icon in the field's current text colour."""
        colour = self._field.palette().color(self._field.foregroundRole()).name()
        if colour != self._colour:
            self._colour = colour
            self.setIcon(glyph_icon(self._glyph, colour, 16))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802  # reason: Qt override
        """A theme switch re-polishes the field; draw the icon again then."""
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange, QEvent.Type.Show):
            self.redraw()
        return super().eventFilter(watched, event)


def add_field_commands(page: QWidget, actions: Iterable[Tuple[str, Callable[[], Any]]]) -> int:
    """Put the commands ``page.FIELD_COMMANDS`` names inside their fields; return how many were added.

    ``FIELD_COMMANDS`` maps a command's label key to the attribute holding the
    ``QLineEdit`` it fills. The Actions menu still lists them, for the keyboard.
    """
    wanted: Mapping[str, str] = getattr(page, "FIELD_COMMANDS", {})
    if not wanted:
        return 0
    added = 0
    for key, handler in actions:
        field = getattr(page, wanted.get(key, ""), None)
        if isinstance(field, QLineEdit) and not field.findChildren(_FieldCommand):
            _FieldCommand(field, key, handler)
            added += 1
    return added


def _holds_a_number(widget: QWidget) -> bool:
    if isinstance(widget, QAbstractSpinBox):
        return True
    if not isinstance(widget, QLineEdit):
        return False
    # A page is dressed as it is built, so a number standing in a field is the page's own default for it.
    return (isinstance(widget.validator(), (QIntValidator, QDoubleValidator))
            or _NUMBER.fullmatch(widget.text()) is not None)


def _layout_of(widget: QWidget, layout: Optional[QLayout]) -> Optional[QLayout]:
    """The layout under ``layout`` that places ``widget`` itself."""
    if layout is None:
        return None
    if layout.indexOf(widget) >= 0:
        return layout
    for index in range(layout.count()):
        item = layout.itemAt(index)
        found = _layout_of(widget, item.layout()) if item is not None else None
        if found is not None:
            return found
    return None


def _grows(layout: QBoxLayout, besides: QWidget) -> bool:
    """Whether another item of the row takes the width a narrower field leaves over."""
    for index in range(layout.count()):
        item = layout.itemAt(index)
        if item is None or not item.expandingDirections() & Qt.Orientation.Horizontal:
            continue
        widget = item.widget()
        if widget is None or (widget is not besides and not _holds_a_number(widget)):
            return True
    return False


def _narrow(field: QWidget) -> None:
    parent = field.parentWidget()
    layout = _layout_of(field, parent.layout()) if parent is not None else None
    if parent is None or layout is None:
        return
    host = parent.parentWidget()
    field.setMaximumWidth(max(NUMBER_WIDTH, field.sizeHint().width()))
    if host is not None and isinstance(_layout_of(parent, host.layout()), FlowLayout):
        # A label and its field in a wrapping row, which gives spare width to whatever can grow: this pair cannot.
        parent.setSizePolicy(QSizePolicy.Policy.Maximum, parent.sizePolicy().verticalPolicy())
    elif isinstance(layout, QHBoxLayout):
        if not _grows(layout, field):
            layout.addStretch(1)
    else:
        field.setMinimumWidth(min(field.maximumWidth(), NUMBER_WIDTH))
        layout.setAlignment(field, _LEFT)


def _dress_text(area: QTextEdit | QPlainTextEdit) -> None:
    placeholder = area.placeholderText().lstrip()
    if (area.isReadOnly() or placeholder[:1] in ("[", "{")) and not area.property(ROLE):
        set_role(area, "code")
    if area.isReadOnly() and not placeholder:
        area.setProperty(_HINTED, True)
        area.setPlaceholderText(_result_hint())


def _result_hint() -> str:
    return language_wrapper.translate("empty_view_hint", "Results appear here once you run a command above.")


def _show_whole_headings(table: QTableView) -> None:
    """Widen each column to its heading, which the default width cut off."""
    header = table.horizontalHeader()
    for column in range(header.count()):
        needed = header.sectionSizeHint(column)
        if not header.isSectionHidden(column) and header.sectionSize(column) < needed:
            header.resizeSection(column, needed)


def dress_fields(page: QWidget) -> None:
    """Fit the number fields and headings and explain the result areas of ``page``; what is done is left alone."""
    for widget in page.findChildren(QWidget):
        if widget.property(_DRESSED):
            continue
        if _holds_a_number(widget):
            widget.setProperty(_DRESSED, True)
            _narrow(widget)
        elif isinstance(widget, (QTextEdit, QPlainTextEdit)):
            widget.setProperty(_DRESSED, True)
            _dress_text(widget)
        elif isinstance(widget, QTableView):
            widget.setProperty(_DRESSED, True)
            _show_whole_headings(widget)


def retranslate_fields(page: QWidget) -> None:
    """Say the field icons' names and the result hints again in the active language, and refit the headings."""
    for command in page.findChildren(_FieldCommand):
        command.retranslate()
    for table in page.findChildren(QTableView):
        _show_whole_headings(table)
    areas: list[QTextEdit | QPlainTextEdit] = [*page.findChildren(QTextEdit), *page.findChildren(QPlainTextEdit)]
    for area in areas:
        if area.property(_HINTED):
            area.setPlaceholderText(_result_hint())


__all__ = ["NUMBER_WIDTH", "add_field_commands", "dress_fields", "retranslate_fields"]
