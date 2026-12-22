"""Ctrl+K from any page: type a few letters, press Enter, and the command runs or the feature opens."""
from dataclasses import dataclass
from typing import List, Optional, Sequence

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPersistentModelIndex, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent, QPainter, QPalette
from PySide6.QtWidgets import (
    QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QStyledItemDelegate, QStyleOptionViewItem,
    QVBoxLayout, QWidget,
)

from je_auto_control.gui.adaptive.empty_views import NO_EMPTY_STATE
from je_auto_control.gui.adaptive.surfaces import set_role
from je_auto_control.gui.feature_search import match_rank
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper

_ITEM, _DETAIL = Qt.ItemDataRole.UserRole, Qt.ItemDataRole.UserRole + 1
_WIDTH, _HEIGHT, _TOP = 560, 420, 72


@dataclass(frozen=True)
class PaletteItem:
    """One line: ``kind`` and ``key`` say what choosing it does, the rest is shown or searched."""

    kind: str
    key: str
    title: str
    detail: str = ""
    keywords: str = ""


class _Line(QStyledItemDelegate):
    """The title on the left, what it belongs to in muted text on the right."""

    def __init__(self, view: QListWidget) -> None:
        super().__init__(view)
        self._view = view

    def sizeHint(self, option: QStyleOptionViewItem,  # noqa: N802  # reason: Qt override
                 index: QModelIndex | QPersistentModelIndex) -> QSize:
        """A row tall enough to read and to hit."""
        hint = super().sizeHint(option, index)
        return QSize(hint.width(), max(hint.height(), option.fontMetrics.height() + 14))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        """Draw the row the style's way, then the detail over its free end."""
        super().paint(painter, option, index)
        detail = str(index.data(_DETAIL) or "")
        if not detail:
            return
        metrics = option.fontMetrics
        title = metrics.horizontalAdvance(str(index.data(Qt.ItemDataRole.DisplayRole)))
        room = QRect(option.rect).adjusted(title + 40, 0, -12, 0)
        if room.width() < 40:
            return
        painter.save()
        painter.setPen(self._view.palette().color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(room, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         metrics.elidedText(detail, Qt.TextElideMode.ElideRight, room.width()))
        painter.restore()


class CommandPalette(QDialog):
    """A search box over the matching commands and features, best match first."""

    #: The chosen item's ``kind`` and ``key``.
    chosen = Signal(str, str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("CommandPalette")
        self._items: List[PaletteItem] = []
        self.search = QLineEdit()
        self.search.setObjectName("CommandPaletteSearch")
        self.search.installEventFilter(self)
        self.search.textChanged.connect(self._fill)
        self.search.returnPressed.connect(self.accept_current)
        self.list = QListWidget()
        self.list.setProperty(NO_EMPTY_STATE, True)
        self.list.setItemDelegate(_Line(self.list))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(self._choose)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        set_role(self.empty, "hint")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.empty, 1)

    def open_with(self, items: Sequence[PaletteItem]) -> None:
        """Show ``items`` near the top of the window, with an empty search."""
        self._items = list(items)
        translate = language_wrapper.translate
        self.search.setPlaceholderText(translate("palette_placeholder", "Type a command or a feature"))
        self.empty.setText(translate("palette_empty", "Nothing matches."))
        self.search.clear()
        self._fill("")
        host = self.parentWidget()
        if host is not None:
            width = min(_WIDTH, max(240, host.width() - 40))
            height = min(_HEIGHT, max(160, host.height() - 120))
            self.resize(width, height)
            self.move(host.mapToGlobal(QPoint((host.width() - width) // 2, _TOP)))
        self.show()
        self.search.setFocus(Qt.FocusReason.PopupFocusReason)

    def _fill(self, query: str) -> None:
        ranked = []
        for order, item in enumerate(self._items):
            fit = match_rank(query, item.title, (item.detail, item.keywords, item.key.replace("_", " "), item.key))
            if fit is not None:
                ranked.append((fit if query.strip() else 0, order, item))
        self.list.clear()
        for _fit, _order, item in sorted(ranked, key=lambda entry: entry[:2]):
            row = QListWidgetItem(item.title)
            row.setData(_ITEM, item)
            row.setData(_DETAIL, item.detail)
            self.list.addItem(row)
        self.list.setCurrentRow(0)
        self.list.setVisible(bool(ranked))
        self.empty.setVisible(not ranked)

    def shown(self) -> List[PaletteItem]:
        """The items the current search leaves, in order."""
        rows = (self.list.item(index) for index in range(self.list.count()))
        return [row.data(_ITEM) for row in rows if row is not None]

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802  # reason: Qt override
        """Up, Down and the page keys move through the list while the search box keeps the cursor."""
        if watched is self.search and event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            steps = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1, Qt.Key.Key_PageDown: 8, Qt.Key.Key_PageUp: -8}
            step = steps.get(Qt.Key(event.key()))
            if step is not None and self.list.count():
                row = self.list.currentRow() + step
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, row)))
                return True
        return super().eventFilter(watched, event)

    def accept_current(self) -> None:
        """Run or open the highlighted line (Enter)."""
        self._choose(self.list.currentItem())

    def _choose(self, row: Optional[QListWidgetItem]) -> None:
        if row is None:
            return
        item = row.data(_ITEM)
        self.close()                    # before it runs: a command may open a dialog of its own
        self.chosen.emit(item.kind, item.key)


__all__ = ["CommandPalette", "PaletteItem"]
