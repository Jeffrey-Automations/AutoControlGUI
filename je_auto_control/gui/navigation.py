"""Home page of the workspace: where to start, and every registered feature on a card per category.

Above the cards stand the panels of :mod:`je_auto_control.gui.home_panels`.
Each category is a card holding one button per registered tab, open or not,
and the search box narrows them as you type -- by name or by what the feature
is for -- so a feature is one click or a few typed letters away. The page only
reports what was chosen; opening it stays with the window that owns the tab
registry.
"""
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from je_auto_control.gui.adaptive.glyphs import GLYPHS, glyph_icon, glyph_pixmap
from je_auto_control.gui.adaptive.surfaces import set_role
from je_auto_control.gui.feature_search import match_rank
from je_auto_control.gui.home_panels import HomePanels
from je_auto_control.gui.language_wrapper.multi_language_wrapper import (
    language_wrapper,
)
from je_auto_control.gui.workspace_tabs import PageScrollArea

Category = Tuple[str, str, str]

#: Narrowest a category card gets before the grid drops to fewer columns.
CARD_MIN_WIDTH = 300
#: Most cards side by side, however wide the window.
MAX_COLUMNS = 3


def _t(key: str, default: str) -> str:
    return language_wrapper.translate(key, default)


def rank(query: str, entry: Dict[str, Any], category_label: str = "") -> Optional[int]:
    """How well ``query`` fits the entry: its title, description, key or category; ``None`` for not at all."""
    key = str(entry.get("key", ""))
    return match_rank(query, str(entry.get("title", "")),
                      (str(entry.get("subtitle", "")), str(entry.get("keywords", "")), key,
                       key.replace("_", " "), category_label))


def matches(query: str, entry: Dict[str, Any], category_label: str = "") -> bool:
    """Whether every word of ``query`` occurs in the entry's title, description, key or category."""
    return rank(query, entry, category_label) is not None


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
    """One registered tab on its category card; bold and in the accent colour while open."""

    def __init__(self, key: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.key = key
        self.entry: Dict[str, Any] = {"key": key}
        self.setObjectName("FeatureTile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)

    def show_entry(self, entry: Dict[str, Any]) -> None:
        """Show the entry's title, whether its tab is open, and what it is for as the tooltip."""
        self.entry = entry
        title, is_open = str(entry.get("title", self.key)), bool(entry.get("visible"))
        self.setText(title.replace("&", "&&"))
        self.setAccessibleName(title)
        if bool(self.property("open")) != is_open:
            self.setProperty("open", is_open)
            self.style().unpolish(self)
            self.style().polish(self)
        self.setToolTip(str(entry.get("subtitle", "")))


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
        self.glyph = QLabel(self)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(self.glyph)
        header.addWidget(self.title, 1)
        header.addWidget(self.count)
        self.features = QGridLayout()
        self.features.setHorizontalSpacing(4)
        self.features.setVerticalSpacing(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 10, 10)
        layout.setSpacing(6)
        layout.addLayout(header)
        layout.addLayout(self.features)
        self.buttons: List[FeatureButton] = []
        self._placed: Tuple[Tuple[str, ...], int] = ((), 0)

    def add_feature(self, key: str) -> FeatureButton:
        """Append a button for the tab ``key``."""
        button = FeatureButton(key, self)
        self.buttons.append(button)
        return button

    def set_glyph_colour(self, colour: str) -> None:
        """Draw the category's icon in ``colour``."""
        if self.category in GLYPHS:
            self.glyph.setPixmap(glyph_pixmap(self.category, colour, 18, self.devicePixelRatioF()))
        self.glyph.setVisible(self.category in GLYPHS)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802  # reason: Qt override
        """Two features side by side when the longest name fits twice."""
        super().resizeEvent(event)
        self.place()

    def _columns(self) -> int:
        """Two where the longest name fits twice, else one."""
        widest = max((button.sizeHint().width() for button in self.buttons), default=0)
        layout = self.layout()
        margins = self.contentsMargins() if layout is None else layout.contentsMargins()
        room = self.width() - margins.left() - margins.right()
        return 2 if room >= 2 * widest + self.features.horizontalSpacing() else 1

    def place(self) -> None:
        """Put the shown buttons in one or two columns, without gaps where a search hid some."""
        shown = [button for button in self.buttons if not button.isHidden()]
        columns = self._columns()
        wanted = (tuple(button.key for button in shown), columns)
        if wanted == self._placed:
            return
        self._placed = wanted
        for button in self.buttons:
            self.features.removeWidget(button)
        rows = (len(shown) + columns - 1) // columns
        for index, button in enumerate(shown):
            self.features.addWidget(button, index % rows, index // rows)     # down, then across: names stay in order
        for column in range(2):
            self.features.setColumnStretch(column, 1 if column < columns else 0)

    def rows(self) -> int:
        """Rows of features at the current width, for sharing the cards out among columns."""
        return max(1, (len(self._placed[0]) + self._placed[1] - 1) // max(1, self._placed[1]))

    def show_label(self, label: str) -> None:
        """Re-read the category title."""
        self.title.setText(label)

    def filter(self, query: str) -> int:
        """Hide the buttons ``query`` does not match, and the card if none is left; return how many remain.

        The count beside the title reads ``shown / total`` while a search hides some.
        """
        shown = 0
        for button in self.buttons:
            hit = matches(query, button.entry, self.title.text())
            button.setHidden(not hit)
            shown += int(hit)
        self.setHidden(shown == 0)
        self.place()
        total = len(self.buttons)
        self.count.setText(str(total) if shown == total else f"{shown} / {total}")
        return shown


class FeatureHome(QWidget):
    """Search box over a grid of category cards listing every registered tab."""

    feature_activated = Signal(str)
    #: A script in the recent list was chosen: its path.
    script_chosen = Signal(str)
    #: The page asked for a script file to be picked and opened.
    open_script_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("FeatureHome")
        self._glyph_colour = "#808080"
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

        self.panels = HomePanels()
        self.panels.start.chosen.connect(self._on_start)
        self.panels.recent.chosen.connect(self.script_chosen)
        self._grid_host = QWidget()
        self._grid_host.setProperty("role", "bare")
        # One box per column, each as tall as its own cards: a grid stretched
        # every card of a row to the tallest one and left the rest of it blank.
        self._column_boxes: List[QVBoxLayout] = []
        columns_row = QHBoxLayout()
        columns_row.setSpacing(16)
        for _index in range(MAX_COLUMNS):
            box = QVBoxLayout()
            box.setSpacing(16)
            columns_row.addLayout(box, 1)
            self._column_boxes.append(box)
        self._columns_row = columns_row
        content = QVBoxLayout(self._grid_host)
        content.setContentsMargins(0, 0, 0, 20)
        content.setSpacing(24)
        content.addWidget(self.panels)
        content.addLayout(columns_row)
        content.addStretch(1)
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
        layout.setSpacing(20)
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
        """Show ``entries`` (``key`` / ``title`` / ``category`` / ``visible`` / ``subtitle``) on a card per category.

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
            self._take(card)
            card.deleteLater()
        self.cards = []
        for category, _label in self._category_labels():
            members = [entry for entry in self._entries if entry.get("category") == category]
            if not members:
                continue
            card = CategoryCard(category, self._grid_host)
            for entry in members:
                card.add_feature(str(entry.get("key"))).clicked.connect(self._on_button_clicked)
            card.set_glyph_colour(self._glyph_colour)
            self.cards.append(card)
        self._columns = 0
        self._reflow()

    def _refresh_labels(self) -> None:
        labels = dict(self._category_labels())
        by_key = {str(entry.get("key")): entry for entry in self._entries}
        for card in self.cards:
            for button in card.buttons:
                button.show_entry(by_key.get(button.key, {"key": button.key}))
            card.show_label(labels.get(card.category, card.category))

    # --- layout --------------------------------------------------------------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802  # reason: Qt override
        """Re-count the columns when the space for the cards changes width."""
        if watched is self.cards_area.viewport() and event.type() == QEvent.Type.Resize:
            self._reflow()
        return False

    def _reflow(self, force: bool = False) -> None:
        """Give each shown card, in order, to the shortest of as many columns as the width allows."""
        columns = columns_for(self.cards_area.viewport().width())
        if columns == self._columns and not force:
            return
        self._columns = columns
        for card in self.cards:
            self._take(card)
        heights = [0] * columns
        for card in self.cards:
            if card.isHidden():
                continue
            target = heights.index(min(heights))
            self._column_boxes[target].addWidget(card)
            heights[target] += card.rows() + 2          # its title and the gap below it take about two rows
        for index, box in enumerate(self._column_boxes):
            self._columns_row.setStretch(index, 1 if index < columns else 0)
            box.addStretch(1)
        self._columns_row.setSpacing(16 if columns > 1 else 0)

    def _take(self, card: CategoryCard) -> None:
        """Take ``card`` out of its column, and the columns' closing stretches with it."""
        for box in self._column_boxes:
            box.removeWidget(card)
            for index in reversed(range(box.count())):
                item = box.itemAt(index)
                if item is not None and item.spacerItem() is not None:
                    box.takeAt(index)

    # --- search --------------------------------------------------------------

    def apply_filter(self, text: str = "") -> int:
        """Hide what ``text`` does not match; return how many features remain."""
        shown = sum(card.filter(text) for card in self.cards)
        self.panels.setVisible(not text.strip())        # while searching, the matches come first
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
        """The best match on screen: a feature of that name before one that only mentions it."""
        query, best, found = self.search.text(), None, None
        for card in self.cards:
            for button in card.buttons:
                fit = None if button.isHidden() else rank(query, button.entry, card.title.text())
                if fit is not None and (best is None or fit < best):
                    best, found = fit, button
        return found

    def activate_first_match(self) -> None:
        """Open the best match for the search (Return in the search box)."""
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

    def _on_start(self, what: str) -> None:
        if what == "open_script":
            self.open_script_requested.emit()
        else:
            self.feature_activated.emit(what)

    def _on_button_clicked(self) -> None:
        button = self.sender()
        if isinstance(button, FeatureButton):
            self.feature_activated.emit(button.key)

    # --- look and language -----------------------------------------------------

    def set_glyph_colour(self, colour: str) -> None:
        """Redraw every icon on the page in ``colour`` (called when the theme changes)."""
        self._glyph_colour = colour
        self._search_icon.setIcon(glyph_icon("search", colour))
        self.panels.start.set_glyph_colour(colour)
        for card in self.cards:
            card.set_glyph_colour(colour)

    def retranslate(self) -> None:
        """Re-read every label from the language wrapper."""
        self.brand.setText(_t("application_name", "AutoControlGUI"))
        self.search.setPlaceholderText(_t("nav_search_placeholder", "Search features (Ctrl+K)"))
        self.empty.setText(_t("nav_no_results", "No feature matches this search."))
        self.panels.retranslate()
        if self._entries:
            self._refresh_labels()
            self.apply_filter(self.search.text())


__all__ = ["CARD_MIN_WIDTH", "CategoryCard", "FeatureButton", "FeatureHome", "MAX_COLUMNS",
           "columns_for", "matches", "rank"]
