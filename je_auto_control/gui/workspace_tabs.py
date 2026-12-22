"""The workspace's tab bar and the scrollable pages behind it.

:class:`PageScrollArea` holds one page and, above it, the page's command bar;
:class:`ScrollableTabs` is the tab widget that wraps every page in one while
still answering with the original page. A tab closes with its cross, a middle
click or its context menu.
"""
from typing import Any, Callable

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QMouseEvent, QPainter, QPaintEvent, QPen, QResizeEvent
from PySide6.QtWidgets import QAbstractButton, QMenu, QScrollArea, QTabBar, QTabWidget, QWidget

from je_auto_control.gui.adaptive.command_bar import CommandBar
from je_auto_control.gui.adaptive.page_height import least_height
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper


class _CloseButton(QAbstractButton):
    """Paint a palette-aware vector cross without loading an image asset."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedSize(20, 20)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.retranslate()

    def retranslate(self) -> None:
        """Refresh the accessible label and tooltip in the active language."""
        self.setAccessibleName(language_wrapper.translate("close_tab", "Close tab"))
        self.setToolTip(self.accessibleName())

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802  # reason: Qt override
        """Draw the close cross and keyboard focus indicator."""
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            colour = self.palette().highlight().color() if self.underMouse() else self.palette().text().color()
            painter.setPen(QPen(colour, 1.6))
            painter.drawLine(QPointF(6, 6), QPointF(14, 14))
            painter.drawLine(QPointF(14, 6), QPointF(6, 14))
            if self.hasFocus():
                painter.drawRoundedRect(2, 2, 16, 16, 3, 3)
        finally:
            painter.end()


class PageScrollArea(QScrollArea):
    """Give a page the whole viewport, and scroll only when the page cannot shrink that far.

    ``QScrollArea.setWidgetResizable(True)`` sizes a page whose layout reports
    height-for-width (any word-wrapped label does) from every item's
    *preferred* height, so a page with a table or text box scrolled in windows
    it fitted. Here the page gets the viewport's size, or its minimum size
    where that is larger (:func:`~je_auto_control.gui.adaptive.page_height.least_height`),
    and its layout shares the rest out as usual.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(False)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.viewport().installEventFilter(self)
        self._bar: CommandBar | None = None
        # Keeps the scroll bar below the command bar, which spans the full width.
        self._bar_gap = QWidget(self)
        self._bar_gap.setFixedHeight(0)
        self.addScrollBarWidget(self._bar_gap, Qt.AlignmentFlag.AlignTop)

    def setWidget(self, widget: QWidget) -> None:  # noqa: N802  # reason: Qt override
        """Hold ``widget`` and size it to the viewport."""
        super().setWidget(widget)
        widget.installEventFilter(self)
        self.fit_page()

    def command_bar(self) -> CommandBar:
        """The bar above the page, made on first use; it takes no room while it has no commands."""
        if self._bar is None:
            self._bar = CommandBar(self)
            self._bar.resized.connect(self._place_bar)
        return self._bar

    def _place_bar(self) -> None:
        bar = self._bar
        if bar is None:
            return
        height = bar.sizeHint().height() if bar.has_commands else 0
        bar.setVisible(height > 0)
        bar.setGeometry(0, 0, self.width(), height)
        if height != self._bar_gap.height():
            self._bar_gap.setFixedHeight(height)
            self.setViewportMargins(0, height, 0, 0)
        bar.raise_()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802  # reason: Qt override
        """Keep the command bar as wide as the area."""
        super().resizeEvent(event)
        self._place_bar()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802  # reason: Qt override
        """Re-fit the page when the viewport is resized or the page's layout changes."""
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest) \
                and (watched is self.viewport() or watched is self.widget()):
            self.fit_page()
        return False

    def fit_page(self) -> None:
        """Size the page to the viewport, never below the page's minimum."""
        page = self.widget()
        if page is None:
            return
        view = self.viewport().size()
        width = max(view.width(), page.minimumSizeHint().width(), page.minimumWidth())
        target = QSize(width, max(view.height(), least_height(page, width)))
        if page.size() != target:
            page.resize(target)


class ScrollableTabs(QTabWidget):
    """Wrap pages in scroll areas while returning original pages to callers.

    ``widget``, ``currentWidget``, ``indexOf`` and ``setCurrentWidget`` retain
    the original page identity used by embedders and the tab registry.
    Removing a page keeps it owned by this widget for subsequent reopening.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTabsClosable(True)
        bar = self.tabBar()
        bar.installEventFilter(self)
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        bar.customContextMenuRequested.connect(self._show_tab_menu)

    def scroll_area(self, index: int) -> QScrollArea | None:
        """Return the scroll container for a page, or None for an invalid index."""
        container = super().widget(index)
        return container if isinstance(container, QScrollArea) else None

    def widget(self, index: int) -> QWidget | None:
        """Return the original page at index."""
        container = self.scroll_area(index)
        return container.widget() if container is not None else None

    def currentWidget(self) -> QWidget | None:  # type: ignore[override]  # noqa: N802  # reason: Qt override; None with no page open
        """Return the original active page."""
        return self.widget(self.currentIndex())

    def indexOf(self, widget: QWidget) -> int:  # noqa: N802  # reason: Qt override
        """Find an original page without exposing its scroll container."""
        return next((index for index in range(self.count()) if self.widget(index) is widget), -1)

    def setCurrentWidget(self, widget: QWidget) -> None:  # noqa: N802  # reason: Qt override
        """Select an original page when it belongs to this tab widget."""
        index = self.indexOf(widget)
        if index >= 0:
            self.setCurrentIndex(index)

    def addTab(self, widget: QWidget, *args: Any) -> int:  # noqa: N802  # reason: Qt overloads
        """Append a page, accepting Qt's title and optional icon arguments."""
        return self.insertTab(self.count(), widget, *args)

    def insertTab(self, index: int, widget: QWidget, *args: Any) -> int:  # noqa: N802  # reason: Qt overloads
        """Insert a scrollable page and a vector close button."""
        container = PageScrollArea(self)
        container.setWidget(widget)
        result = super().insertTab(index, container, *args)
        self._install_close_button(result, widget)
        return result

    def insert_pinned_tab(self, index: int, widget: QWidget, title: str) -> int:
        """Insert a scrollable page that has no close button, so it can only be closed in code."""
        result = self.insertTab(index, widget, title)
        self._remove_tab_buttons(result)
        return result

    def closable(self, index: int) -> bool:
        """Whether the tab at ``index`` has a close button; a pinned one has none."""
        return isinstance(self.tabBar().tabButton(index, QTabBar.ButtonPosition.RightSide), _CloseButton)

    def close_tabs(self, keep: QWidget | None = None) -> None:
        """Ask for every closable tab to be closed, except the page ``keep``."""
        pages = [self.widget(index) for index in range(self.count()) if self.closable(index)]
        for page in pages:
            if page is not None and page is not keep:
                self.tabCloseRequested.emit(self.indexOf(page))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802  # reason: Qt override
        """Close a tab on a middle click, as browsers and editors do."""
        if (watched is self.tabBar() and event.type() == QEvent.Type.MouseButtonRelease
                and isinstance(event, QMouseEvent) and event.button() == Qt.MouseButton.MiddleButton):
            index = self.tabBar().tabAt(event.position().toPoint())
            if index >= 0 and self.closable(index):
                self.tabCloseRequested.emit(index)
                return True
        return super().eventFilter(watched, event)

    def tab_menu(self, index: int) -> QMenu:
        """The context menu of the tab at ``index``: close it, the others, or all of them."""
        page, menu = self.widget(index), QMenu(self)
        others = any(self.closable(other) for other in range(self.count()) if other != index)

        def add(key: str, default: str, handler: Callable[[], Any], enabled: bool) -> None:
            menu.addAction(language_wrapper.translate(key, default), handler).setEnabled(enabled)
        add("close_tab", "Close tab", lambda: self.tabCloseRequested.emit(self.indexOf(page)) if page else None,
            self.closable(index))
        add("close_other_tabs", "Close other tabs", lambda: self.close_tabs(page), others)
        add("close_all_tabs", "Close all tabs", self.close_tabs, others or self.closable(index))
        return menu

    def _show_tab_menu(self, position: QPoint) -> None:
        index = self.tabBar().tabAt(position)
        if index >= 0:
            menu = self.tab_menu(index)
            menu.aboutToHide.connect(menu.deleteLater)
            menu.popup(self.tabBar().mapToGlobal(position))

    def _remove_tab_buttons(self, index: int) -> None:
        tab_bar = self.tabBar()
        for side in (QTabBar.ButtonPosition.LeftSide, QTabBar.ButtonPosition.RightSide):
            old_button = tab_bar.tabButton(index, side)
            if old_button is not None:
                tab_bar.setTabButton(index, side, None)
                old_button.deleteLater()

    def _install_close_button(self, index: int, widget: QWidget) -> None:
        tab_bar = self.tabBar()
        self._remove_tab_buttons(index)
        button = _CloseButton(tab_bar)
        button.clicked.connect(lambda: self.tabCloseRequested.emit(self.indexOf(widget)))
        tab_bar.setTabButton(index, QTabBar.ButtonPosition.RightSide, button)

    def replace_page(self, old: QWidget, new: QWidget) -> bool:
        """Put ``new`` in ``old``'s place, keeping the tab's index, title and selection.

        ``old`` is detached but not deleted. ``False`` when ``old`` is not a page here.
        """
        index = self.indexOf(old)
        container = self.scroll_area(index) if index >= 0 else None
        if container is None:
            return False
        detached = container.takeWidget()
        if detached is not None:
            detached.setParent(None)
        container.setWidget(new)
        self._install_close_button(index, new)
        return True

    def removeTab(self, index: int) -> None:  # noqa: N802  # reason: Qt override
        """Remove the scroll container while retaining ownership of its page."""
        container = self.scroll_area(index)
        if container is None:
            return
        page = container.takeWidget()
        if isinstance(container, PageScrollArea):
            container.command_bar().set_commands(())        # its handlers would keep a closed page alive
        if page is not None:
            page.setParent(self)
            page.hide()
        super().removeTab(index)
        container.setParent(None)
        container.deleteLater()

    def clear(self) -> None:
        """Remove every tab while keeping its original page alive."""
        while self.count():
            self.removeTab(self.count() - 1)

    def retranslate(self) -> None:
        """Refresh the labels of the visible close buttons."""
        for index in range(self.count()):
            button = self.tabBar().tabButton(index, QTabBar.ButtonPosition.RightSide)
            if isinstance(button, _CloseButton):
                button.retranslate()


class UnbuiltPage(QWidget):
    """Stands in the tab bar for a start-up tab that has not been built yet."""

    def __init__(self, key: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tab_key = key
