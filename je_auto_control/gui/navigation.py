"""Home page of the workspace: every registered feature on a card per category.

Each category is a card holding one button per registered tab, open or not,
and the search box above the cards narrows them as you type, so a feature is
one click or a few typed letters away. The page only reports which key was
chosen; opening the tab stays with the window that owns the tab registry.
"""
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from je_auto_control.gui.adaptive.flow_layout import FlowLayout
from je_auto_control.gui.adaptive.glyphs import glyph_icon
from je_auto_control.gui.adaptive.surfaces import set_role
from je_auto_control.gui.language_wrapper.multi_language_wrapper import (
    language_wrapper,
)
from je_auto_control.gui.workspace import PageScrollArea

Category = Tuple[str, str, str]

#: Narrowest a category card gets before the grid drops to fewer columns.
CARD_MIN_WIDTH = 300
#: Most cards side by side, however wide the window.
MAX_COLUMNS = 3


def _t(key: str, default: str) -> str:
    return language_wrapper.translate(key, default)


def matches(query: str, entry: Dict[str, Any], category_label: str = "") -> bool:
    """Whether every word of ``query`` occurs in the entry's title, key or category."""
    haystack = " ".join((str(entry.get("title", "")), str(entry.get("key", "")).replace("_", " "),
                         str(entry.get("key", "")), category_label)).casefold()
    return all(word in haystack for word in query.casefold().split())


def columns_for(width: int) -> int:
    """How many cards fit side by side in ``width`` pixels (at least one)."""
    return max(1, min(MAX_COLUMNS, width // CARD_MIN_WIDTH))


class _SearchField(QLineEdit):
    """Line edit that hands Down to the first feature below it."""

    move_down = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802  # reason: Qt override
        if event.key() == Qt.Key.Key_Down:
            self.move_down.emit()
            return
        super().keyPressEvent(event)


class FeatureButton(QPushButton):
    """One registered tab on its category card; bold and outlined in the accent while open."""

    def __init__(self, key: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.key = key
        self.setObjectName("FeatureTile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)

    def show_entry(self, title: str, is_open: bool) -> None:
        """Show ``title`` and whether the tab is open in the workspace."""
        self.setText(title)
        self.setAccessibleName(title)
        if bool(self.property("open")) != is_open:
            self.setProperty("open", is_open)
            self.style().unpolish(self)
            self.style().polish(self)
        self.setToolTip(_t("nav_open_hint", "Open in the workspace") if is_open else "")


class CategoryCard(QFrame):
    """A card naming one category, how many features it holds, and a button per feature."""

    def __init__(self, category: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.category = category
        self.setObjectName("FeatureCard")
        set_role(self, "card")
        self.title = QLabel(self)
        set_role(self.title, "sectionTitle")
        self.count = QLabel(self)
        set_role(self.count, "hint")
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self.title, 1)
        header.addWidget(self.count)
        self.features = FlowLayout(spacing=8)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addLayout(self.features)
        layout.addStretch(1)
        self.buttons: List[FeatureButton] = []

    def add_feature(self, key: str) -> FeatureButton:
        """Append a button for the tab ``key``."""
        button = FeatureButton(key, self)
        self.features.addWidget(button)
        self.buttons.append(button)
        return button

    def show_label(self, label: str) -> None:
        """Re-read the category title."""
        self.title.setText(label)

    def filter(self, query: str) -> int:
        """Hide the buttons ``query`` does not match, and the card if none is left; return how many remain.

        The count beside the title reads ``shown / total`` while a search hides some.
        """
        shown = 0
        for button in self.buttons:
            hit = matches(query, {"title": button.text(), "key": button.key}, self.title.text())
            button.setHidden(not hit)
            shown += int(hit)
        self.setHidden(shown == 0)
        total = len(self.buttons)
        self.count.setText(str(total) if shown == total else f"{shown} / {total}")
        return shown


class FeatureHome(QWidget):
    """Search box over a grid of category cards listing every registered tab."""

    feature_activated = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("FeatureHome")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._entries: List[Dict[str, Any]] = []
        self._categories: Sequence[Category] = ()
        self._shape: Tuple[Tuple[str, str], ...] = ()
        self._columns = 0
        self.cards: List[CategoryCard] = []

        self.brand = QLabel(self)
        self.brand.setObjectName("FeatureHomeBrand")
        self.search = _SearchField(self)
        self.search.setObjectName("FeatureHomeSearch")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(480)
        self.search.textChanged.connect(self.apply_filter)
        self.search.returnPressed.connect(self.activate_first_match)
        self.search.move_down.connect(self._focus_first_match)
        self._search_icon = self.search.addAction(glyph_icon("search", "#808080"),
                                                  QLineEdit.ActionPosition.LeadingPosition)

        self._grid_host = QWidget()
        self._grid_host.setProperty("role", "bare")
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(16)
        self.cards_area = PageScrollArea(self)
        self.cards_area.setWidget(self._grid_host)
        self.cards_area.viewport().installEventFilter(self)

        self.empty = QLabel(self)
        self.empty.setObjectName("FeatureHomeEmpty")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.empty.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 0)
        layout.setSpacing(16)
        top = QHBoxLayout()
        top.addWidget(self.brand)
        top.addStretch(1)
        top.addWidget(self.search, 2)
        layout.addLayout(top)
        layout.addWidget(self.cards_area, 1)
        layout.addWidget(self.empty, 1)
        self.retranslate()

    # --- content -------------------------------------------------------------

    def set_entries(self, entries: Iterable[Dict[str, Any]], categories: Sequence[Category]) -> None:
        """Show ``entries`` (``key`` / ``title`` / ``category`` / ``visible``) on a card per category.

        A category is ``(key, title_key, default_title)``; entries of a
        category not listed come last, under the category key itself. When
        only titles or open states changed, the cards are updated in place,
        so keyboard focus survives a tab opening.
        """
        self._entries = [dict(entry) for entry in entries]
        self._categories = tuple(categories)
        shape = tuple((str(entry.get("category", "")), str(entry.get("key", ""))) for entry in self._entries)
        if shape != self._shape:
            self._shape = shape
            self._rebuild()
        self._refresh_labels()
        self.apply_filter(self.search.text())

    def _category_labels(self) -> List[Tuple[str, str]]:
        labels = [(key, _t(title_key, default)) for key, title_key, default in self._categories]
        known = {key for key, _label in labels}
        for entry in self._entries:
            category = str(entry.get("category", ""))
            if category not in known:
                known.add(category)
                labels.append((category, category.title()))
        return labels

    def _rebuild(self) -> None:
        for card in self.cards:
            self._grid.removeWidget(card)
            card.deleteLater()
        self.cards = []
        for category, _label in self._category_labels():
            members = [entry for entry in self._entries if entry.get("category") == category]
            if not members:
                continue
            card = CategoryCard(category, self._grid_host)
            for entry in members:
                card.add_feature(str(entry.get("key"))).clicked.connect(self._on_button_clicked)
            self.cards.append(card)
        self._columns = 0
        self._reflow()

    def _refresh_labels(self) -> None:
        labels = dict(self._category_labels())
        by_key = {str(entry.get("key")): entry for entry in self._entries}
        for card in self.cards:
            for button in card.buttons:
                entry = by_key.get(button.key, {})
                button.show_entry(str(entry.get("title", button.key)), bool(entry.get("visible")))
            card.show_label(labels.get(card.category, card.category))

    # --- layout --------------------------------------------------------------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802  # reason: Qt override
        """Re-count the columns when the space for the cards changes width."""
        if watched is self.cards_area.viewport() and event.type() == QEvent.Type.Resize:
            self._reflow()
        return False

    def _reflow(self, force: bool = False) -> None:
        """Place the shown cards left to right in as many columns as the width allows."""
        columns = columns_for(self.cards_area.viewport().width())
        if columns == self._columns and not force:
            return
        self._columns = columns
        for card in self.cards:
            self._grid.removeWidget(card)
        shown = [card for card in self.cards if not card.isHidden()]
        for index, card in enumerate(shown):
            self._grid.addWidget(card, index // columns, index % columns)
        self._set_stretches(columns, (len(shown) + columns - 1) // columns)

    def _set_stretches(self, columns: int, rows: int) -> None:
        """Share the width among the used columns; let the row after the last card take the spare height."""
        for column in range(MAX_COLUMNS):
            self._grid.setColumnStretch(column, 1 if column < columns else 0)
        for row in range(len(self.cards) + 1):
            self._grid.setRowStretch(row, 1 if row == rows else 0)

    # --- search --------------------------------------------------------------

    def apply_filter(self, text: str = "") -> int:
        """Hide what ``text`` does not match; return how many features remain."""
        shown = sum(card.filter(text) for card in self.cards)
        self.cards_area.setVisible(shown > 0)
        self.empty.setVisible(shown == 0)
        self._reflow(force=True)
        return shown

    def visible_keys(self) -> List[str]:
        """Keys of the features the current search leaves on screen, card by card."""
        return [button.key for card in self.cards for button in card.buttons if not button.isHidden()]

    def card_titles(self) -> List[str]:
        """Titles of the cards the current search leaves on screen, in order."""
        return [card.title.text() for card in self.cards if not card.isHidden()]

    def button_for(self, key: str) -> Optional[FeatureButton]:
        """The button that opens ``key``, or ``None``."""
        return next((button for card in self.cards for button in card.buttons if button.key == key), None)

    def _first_match(self) -> Optional[FeatureButton]:
        return next((button for card in self.cards for button in card.buttons if not button.isHidden()), None)

    def activate_first_match(self) -> None:
        """Open the first feature the search shows (Return in the search box)."""
        button = self._first_match()
        if button is not None:
            self.feature_activated.emit(button.key)

    def _focus_first_match(self) -> None:
        button = self._first_match()
        if button is not None:
            button.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def focus_search(self) -> None:
        """Put the cursor in the search box with its text selected."""
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search.selectAll()

    def _on_button_clicked(self) -> None:
        button = self.sender()
        if isinstance(button, FeatureButton):
            self.feature_activated.emit(button.key)

    # --- look and language -----------------------------------------------------

    def set_glyph_colour(self, colour: str) -> None:
        """Redraw the search box's icon in ``colour`` (called when the theme changes)."""
        self._search_icon.setIcon(glyph_icon("search", colour))

    def retranslate(self) -> None:
        """Re-read every label from the language wrapper."""
        self.brand.setText(_t("application_name", "AutoControlGUI"))
        self.search.setPlaceholderText(_t("nav_search_placeholder", "Search features (Ctrl+K)"))
        self.empty.setText(_t("nav_no_results", "No feature matches this search."))
        if self._entries:
            self._refresh_labels()
            self.apply_filter(self.search.text())


__all__ = ["CARD_MIN_WIDTH", "CategoryCard", "FeatureButton", "FeatureHome", "MAX_COLUMNS",
           "columns_for", "matches"]
