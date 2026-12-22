"""Registry-owned tab workspace with scrollable pages and passive execution details."""
import weakref
from typing import Any, Callable, Iterable, List, Optional, Tuple

from PySide6.QtCore import QMetaObject, QObject, Qt, Signal, Slot
from PySide6.QtGui import QHideEvent, QKeySequence, QResizeEvent, QShortcut, QShowEvent
from PySide6.QtWidgets import QHBoxLayout, QSplitter, QVBoxLayout, QWidget

from je_auto_control.gui._i18n_helpers import TranslatableMixin
from je_auto_control.gui.adaptive.command_bar import WINDOW_COMMANDS, CommandBar, inline_commands
from je_auto_control.gui.adaptive.overlay import OverlayDrawer
from je_auto_control.gui.adaptive.empty_views import show_empty_states
from je_auto_control.gui.adaptive.page_banner import add_page_banner, refresh_permission
from je_auto_control.gui.adaptive.page_fields import add_field_commands, dress_fields, retranslate_fields
from je_auto_control.gui.adaptive.responsive import fit_to_width
from je_auto_control.gui.adaptive.surfaces import (
    add_page_header, optional_text, retranslate_surfaces, set_page_margins,
)
from je_auto_control.gui.run_status import RunMonitor, RunStatus
from je_auto_control.gui.tab_registry import MenuActions, TabEntry, TabRegistry, WidgetFactory
from je_auto_control.gui.language_wrapper.english import english_word_dict
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
from je_auto_control.gui.workspace_details import (
    ExecutionDetails, ExecutionDetailsPane, ExecutionDetailsSource, details_sources,
)
from je_auto_control.gui.workspace_tabs import PageScrollArea, ScrollableTabs, UnbuiltPage


#: Narrower than this, the end of the tab bar leaves out what is running and keeps the light and Stop.
_COMPACT_CORNER = 760


class WorkspaceShell(TranslatableMixin, QWidget):
    """Present one supplied tab registry and the active page's execution details.

    Of the tabs registered as open at start-up, only the first is built then;
    each of the others shows an empty stand-in until it is selected or its
    widget is asked for, and is built in that tab's place at that moment.
    Remote Desktop alone took about 0.9 s of the start-up.

    A window may also pin a home page in front of every tab
    (:meth:`set_home_page`); it has no close button, is not a registered tab,
    and stays when every feature tab is closed.

    Above each page a :class:`~je_auto_control.gui.adaptive.command_bar.CommandBar`
    shows the page's commands, and the end of the tab bar says what runs and
    stops it (:mod:`je_auto_control.gui.run_status`).
    """

    tabs_changed = Signal()
    current_tab_changed = Signal()
    details_visibility_changed = Signal(bool)

    def __init__(self, registry: TabRegistry, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tr_init()
        self.tab_registry = registry
        self._unbuilt: dict[str, UnbuiltPage] = {}
        self._home: QWidget | None = None
        self._home_title_key = ""
        self.tabs = ScrollableTabs()
        self.tabs.setObjectName("WorkspaceTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setMinimumSize(360, 240)
        self.tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        self.details = ExecutionDetailsPane()
        self._details_source: weakref.ReferenceType[ExecutionDetailsSource] | None = None
        self._details_connection: QMetaObject.Connection | None = None
        self._build_corner()
        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._splitter.addWidget(self.tabs)
        self._splitter.addWidget(self.details)
        self._splitter.setCollapsible(0, False)
        self._splitter.setStretchFactor(0, 1)
        self.details.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._splitter)
        # Narrow windows show the details over the tabs instead of beside them.
        self._details_drawer = OverlayDrawer(self, Qt.Edge.RightEdge, "DetailsOverlay")
        self._details_drawer.closed.connect(self._on_details_drawer_closed)
        self._details_overlay = False
        owner = weakref.ref(self)

        def closed(page: QWidget) -> None:
            shell = owner()
            if shell is not None:
                shell._detach_closed_tab(page)
        self.destroyed.connect(registry.subscribe_close(closed))
        self.tabs.currentChanged.connect(self._on_current_tab_changed)
        details_sources().appeared.connect(self._on_details_source_appeared)
        for entry in registry.entries:
            if entry.default_visible:
                self.show_tab(entry.key)
        self._bind_details()
        self._refresh_command_bar()
        run = QShortcut(QKeySequence("Ctrl+Return"), self)
        run.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        run.activated.connect(self.run_primary_command)

    # --- commands and running work ---------------------------------------------

    def _build_corner(self) -> None:
        """The end of the tab bar: what runs and Stop, then whatever the window adds."""
        self.run_monitor = RunMonitor(self)
        self.run_status = RunStatus(self.run_monitor)
        self._corner = QWidget(self.tabs)
        self._corner.setProperty("role", "bare")
        row = QHBoxLayout(self._corner)
        row.setContentsMargins(0, 0, 4, 0)
        row.setSpacing(4)
        row.addWidget(self.run_status)
        self.tabs.setCornerWidget(self._corner, Qt.Corner.TopRightCorner)

    def add_corner_widget(self, widget: QWidget) -> None:
        """Put ``widget`` at the end of the tab bar, after Stop."""
        layout = self._corner.layout()
        if layout is not None:
            layout.addWidget(widget)

    def open_pages(self) -> List[Tuple[str, QWidget]]:
        """The title and page of every tab built so far, whether or not it is on screen."""
        return [(language_wrapper.translate(entry.title_key, entry.title_key), entry.widget)
                for entry in self._built_entries() if isinstance(entry.widget, QWidget)]

    def stop_running(self) -> int:
        """Stop everything that runs, on any page or started elsewhere; return how much was asked to stop."""
        return self.run_monitor.stop_all()

    def _current_entry(self) -> Optional[TabEntry]:
        page = self.tabs.currentWidget()
        return next((entry for entry in self._built_entries() if entry.widget is page), None)

    def command_bar(self) -> CommandBar | None:
        """The command bar of the page on screen, or ``None`` when no tab is open."""
        area = self.tabs.scroll_area(self.tabs.currentIndex())
        return area.command_bar() if isinstance(area, PageScrollArea) else None

    def _refresh_command_bar(self) -> None:
        """Show the current page's commands above it; a page that lays out its own gets no bar."""
        entry, bar = self._current_entry(), self.command_bar()
        if entry is None or bar is None or entry.primary is None:
            return
        bar.set_commands(self.current_tab_menu_actions(), entry.primary,
                         WINDOW_COMMANDS.union(inline_commands(entry.widget)))

    def run_primary_command(self) -> bool:
        """Run the current page's main command (Ctrl+Enter); ``False`` when it has none."""
        bar = self.command_bar()
        return bar is not None and bar.run_primary()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802  # reason: Qt override
        """Drop the words at the end of the tab bar when the window is narrow."""
        super().resizeEvent(event)
        self.run_status.set_compact(event.size().width() < _COMPACT_CORNER)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802  # reason: Qt override
        """Follow runs started elsewhere while the window is on screen."""
        super().showEvent(event)
        self.run_monitor.set_polling(True)

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802  # reason: Qt override
        """Nobody sees the light now: stop looking."""
        super().hideEvent(event)
        self.run_monitor.set_polling(False)

    # --- the home page ---------------------------------------------------------

    @property
    def home_page(self) -> QWidget | None:
        """The pinned page in front of every tab, or ``None`` when no window gave one."""
        return self._home

    def set_home_page(self, page: QWidget, title_key: str) -> None:
        """Pin ``page`` as the first tab, titled ``title_key``, and select it.

        A home page set before is unpinned and kept, like a closed tab's page.
        """
        if self._home is not None and self._home is not page:
            index = self.tabs.indexOf(self._home)
            if index != -1:
                self.tabs.removeTab(index)
        elif self._home is page:
            return
        self._home, self._home_title_key = page, title_key
        self.tabs.insert_pinned_tab(0, page, language_wrapper.translate(title_key, title_key))
        self.tabs.setCurrentWidget(page)
        self.tabs_changed.emit()

    def show_home(self) -> bool:
        """Select the home page; ``False`` when there is none."""
        if self._home is None:
            return False
        self.tabs.setCurrentWidget(self._home)
        return True

    def _pinned_count(self) -> int:
        return int(self._home is not None and self.tabs.indexOf(self._home) != -1)

    def set_details_visible(self, visible: bool) -> None:
        """Expand or collapse execution details without starting any work."""
        if self._details_overlay:
            self.details.setVisible(True)
            if visible:
                self._details_drawer.open_drawer()
            else:
                self._details_drawer.hide()
        else:
            self.details.setVisible(visible)
            if visible:
                self._splitter.setSizes([max(360, self.width() - 260), 260])
        self.details_visibility_changed.emit(visible)

    def details_visible(self) -> bool:
        """Whether execution details are on screen, docked or in their drawer."""
        return self._details_drawer.is_open if self._details_overlay else not self.details.isHidden()

    @property
    def details_overlay(self) -> bool:
        """Whether details open as a drawer over the tabs rather than as a column beside them."""
        return self._details_overlay

    def set_details_overlay(self, enabled: bool) -> None:
        """Move execution details into a right-hand drawer (narrow window) or back beside the tabs."""
        if enabled == self._details_overlay:
            return
        visible = self.details_visible()
        self._details_overlay = enabled
        if enabled:
            self._details_drawer.set_content(self.details)
            if visible:
                self._details_drawer.open_drawer()
            return
        self._details_drawer.hide()
        self._details_drawer.set_content(None)
        self._splitter.addWidget(self.details)
        self.details.setVisible(visible)
        if visible:
            self._splitter.setSizes([max(360, self.width() - 260), 260])

    def _on_details_drawer_closed(self) -> None:
        """Escape or a click beside the drawer closed it: report the details as hidden."""
        self.details_visibility_changed.emit(False)

    def _bind_details(self) -> None:
        if self._details_connection is not None:
            QObject.disconnect(self._details_connection)
            self._details_connection = None
        self._details_source = None
        page = self.tabs.currentWidget()
        if page is not None:
            refresh_permission(page)
        source = None if page is None else page.findChild(
            ExecutionDetailsSource, options=Qt.FindChildOption.FindDirectChildrenOnly,
        )
        if source is None:
            self.details.display(None, selected=page is not None)
        else:
            self._details_source = weakref.ref(source)
            self._details_connection = source.changed.connect(self._on_details_changed)
            self.details.display(source.snapshot, selected=True)

    @Slot(object)
    def _on_details_source_appeared(self, source: ExecutionDetailsSource) -> None:
        """The current page gained a source after it was bound: show what it publishes."""
        if self._details_source is None and source.parent() is self.tabs.currentWidget():
            self._bind_details()

    @Slot(object)
    def _on_details_changed(self, snapshot: ExecutionDetails) -> None:
        source = None if self._details_source is None else self._details_source()
        if source is not None and self.sender() is source:
            self.details.display(snapshot, selected=True)

    def _add_tab(
            self, key: str, title_key: str, widget: QWidget | WidgetFactory,
            category: str = "core", default_visible: bool = False,
            actions: MenuActions = (), primary: Optional[str] = "",
    ) -> None:
        """Register a tab from a widget, or from a factory called on first open."""
        if isinstance(widget, QWidget):
            built = widget
            entry = TabEntry(key=key, title_key=title_key, factory=lambda: built,
                             category=category, default_visible=default_visible, actions=actions,
                             retain_on_close=True, primary=primary)
        else:
            owner = weakref.ref(self)

            def adopt(page: QWidget) -> None:
                shell = owner()
                if shell is not None:
                    shell._adopt_built_page(key, page)
            entry = TabEntry(key=key, title_key=title_key, factory=widget,
                             category=category, default_visible=default_visible, actions=actions,
                             retain_on_close=False,
                             on_build=adopt, primary=primary)
        self.tab_registry.add(entry)
        title = language_wrapper.translate(title_key, title_key)
        if default_visible and not isinstance(widget, QWidget) and self.tabs.count() > 0:
            self._unbuilt[key] = page = UnbuiltPage(key)
            self.tabs.addTab(page, title)
        elif default_visible:
            self._dress(key, entry.widget)
            self.tabs.addTab(entry.widget, title)
        elif isinstance(widget, QWidget):
            WorkspaceShell._adopt_hidden_tab(self, entry.widget)

    def _adopt_built_page(self, key: str, page: QWidget) -> None:
        """Seat a newly built page in its stand-in's tab, or keep it hidden and owned."""
        self._dress(key, page)
        stand_in = self._unbuilt.pop(key, None)
        if stand_in is not None and self.tabs.replace_page(stand_in, page):
            stand_in.deleteLater()
            return
        self._adopt_hidden_tab(page)

    def _dress(self, key: str, page: QWidget) -> None:
        """Give a page its header and let its controls shrink with the window; repeat calls are no-ops."""
        entry = self._find_entry(key)
        if entry is not None:
            add_page_header(page, entry.title_key, f"{entry.title_key}_subtitle")
        add_page_banner(page)
        set_page_margins(page)
        fit_to_width(page)
        dress_fields(page)
        if entry is not None:
            add_field_commands(page, self._actions_of(entry, page))
        show_empty_states(page)

    def _drop_unbuilt(self, key: str) -> bool:
        """Close a start-up tab that was never built; ``False`` when ``key`` has none."""
        stand_in = self._unbuilt.pop(key, None)
        if stand_in is None:
            return False
        index = self.tabs.indexOf(stand_in)
        if index != -1:
            self.tabs.removeTab(index)
        stand_in.deleteLater()
        self.tabs_changed.emit()
        return True

    def _adopt_hidden_tab(self, widget: QWidget) -> None:
        # Owned from the start: an unparented hidden tab outlived this
        # widget, and one a registry held a listener of (Presence) kept
        # its timer running after every window that built it was gone.
        if self.tabs.indexOf(widget) == -1:
            widget.setParent(self)
            widget.hide()

    @staticmethod
    def _is_built(entry: Any) -> bool:
        return bool(getattr(entry, "built", True))

    def _built_entries(self) -> List[Any]:
        return [entry for entry in self.tab_registry.entries if self._is_built(entry)]

    def _is_open(self, entry: Any) -> bool:
        if entry.key in self._unbuilt:
            return True
        return self._is_built(entry) and self.tabs.indexOf(entry.widget) != -1

    def _on_current_tab_changed(self, _index: int) -> None:
        page = self.tabs.currentWidget()
        if isinstance(page, UnbuiltPage):
            self.tab_registry.open(page.tab_key)   # builds it into the stand-in's place
        self._bind_details()
        self._refresh_command_bar()
        self.current_tab_changed.emit()

    def current_tab_menu_actions(self) -> list[tuple[str, Callable[[], Any]]]:
        """Return ``[(label_key, callable), ...]`` for the active tab.

        Core tabs declare their actions at registration time; feature tabs
        may instead expose a ``menu_actions()`` method returning the same
        shape. The menu bar renders these under the Actions menu so tabs
        stay button-free.
        """
        widget = self.tabs.currentWidget()
        if widget is None:
            return []
        entry = next((entry for entry in self._built_entries() if entry.widget is widget), None)
        return self._actions_of(entry, widget) if entry is not None else []

    @staticmethod
    def _actions_of(entry: TabEntry, page: QWidget) -> list[tuple[str, Callable[[], Any]]]:
        """The commands declared for ``entry``, else the ones ``page`` declares itself."""
        if entry.actions:
            return list(entry.actions)
        provider = getattr(page, "menu_actions", None)
        return list(provider()) if callable(provider) else []

    def _find_entry(self, key: str) -> TabEntry | None:
        for entry in self.tab_registry.entries:
            if entry.key == key:
                return entry
        return None

    def sync_engine_tabs(self) -> None:
        """Let every built tab that mirrors an engine re-read its state (after Tools > Start).

        A tab not built yet reads the engine when it is.
        """
        for entry in self.tab_registry.entries:
            if not WorkspaceShell._is_built(entry):
                continue
            sync = getattr(entry.widget, "sync_with_engine", None)
            if callable(sync):
                sync()

    def list_registered_tabs(self) -> list[dict[str, Any]]:
        """Return metadata for the View → Tabs menu and the navigation panel.

        Reading it builds nothing: a tab never opened is listed as not visible.
        """
        return [
            {
                "key": entry.key,
                "title": language_wrapper.translate(entry.title_key, entry.title_key),
                "visible": self._is_open(entry),
                "category": entry.category,
                "subtitle": optional_text(f"{entry.title_key}_subtitle"),
                # So that a feature's English name finds it whatever the window's language.
                "keywords": " ".join(english_word_dict.get(name, "")
                                     for name in (entry.title_key, f"{entry.title_key}_subtitle")),
            }
            for entry in self.tab_registry.entries
        ]

    def current_tab_key(self) -> Optional[str]:
        """Key of the tab on screen, or ``None`` when every tab is closed."""
        widget = self.tabs.currentWidget()
        if isinstance(widget, UnbuiltPage):
            return widget.tab_key
        for entry in self._built_entries():
            if entry.widget is widget:
                return str(entry.key)
        return None

    def _target_index(self, key: str) -> int:
        """Where the tab ``key`` goes among the open ones: registration order, after the home page."""
        keys = [entry.key for entry in self.tab_registry.entries]
        before = set(keys[:keys.index(key)])
        return self._pinned_count() + len(before.intersection(self.open_tab_keys()))

    def open_tab_keys(self) -> List[str]:
        """Keys of the open tabs, in the order of the tab bar."""
        return [entry.key for entry in self.tab_registry.entries if self._is_open(entry)]

    def restore_tabs(self, keys: Iterable[str]) -> None:
        """Leave exactly ``keys`` open; a tab opened here is built when it is first selected.

        Unknown keys are ignored: the tabs may have been saved by another version.
        """
        wanted = set(keys)
        for entry in self.tab_registry.entries:
            if self._is_open(entry):
                if entry.key not in wanted:
                    self.close_tab(entry.key)
            elif entry.key in wanted:
                index, page = self._target_index(entry.key), UnbuiltPage(entry.key)
                self._unbuilt[entry.key] = page
                self.tabs.insertTab(index, page, language_wrapper.translate(entry.title_key, entry.title_key))
        self.tabs_changed.emit()

    def close_current_tab(self) -> None:
        """Close the tab on screen (Ctrl+W); a pinned page stays."""
        index = self.tabs.currentIndex()
        if index >= 0 and self.tabs.closable(index):
            self._on_tab_close_requested(index)

    def show_tab(self, key: str) -> None:
        """Open the tab ``key`` (building it if this is its first time) and select it.

        One that is already open is left where it is; :meth:`activate_tab` brings it to the front.
        """
        entry = self._find_entry(key)
        if entry is None or self._is_open(entry):
            return
        target_index = self._target_index(key)
        title = language_wrapper.translate(entry.title_key, entry.title_key)
        page = self.tab_registry.open(key)
        self._dress(key, page)
        self.tabs.insertTab(target_index, page, title)
        self.tabs.setCurrentWidget(page)
        self.tabs_changed.emit()

    def activate_tab(self, key: str) -> bool:
        """Bring the tab ``key`` to the front, opening it first if needed."""
        entry = self._find_entry(key)
        if entry is None:
            return False
        if self._is_open(entry):
            self.tabs.setCurrentWidget(entry.widget)
        else:
            self.show_tab(key)
        return True

    def hide_tab(self, key: str) -> None:
        """Close the tab ``key``; its widget is kept for the next time it is opened."""
        entry = self._find_entry(key)
        if entry is None or self._drop_unbuilt(key) or not self._is_built(entry):
            return
        index = self.tabs.indexOf(entry.widget)
        if index != -1:
            self.tabs.removeTab(index)
            self.tabs_changed.emit()

    def _on_tab_close_requested(self, index: int) -> None:
        widget = self.tabs.widget(index)
        if isinstance(widget, UnbuiltPage):
            self._drop_unbuilt(widget.tab_key)
            return
        for entry in self._built_entries():
            if entry.widget is widget:
                self.close_tab(entry.key)
                return

    def close_tab(self, key: str) -> None:
        """Release a feature and its page-owned resources.

        Unlike ``hide_tab``, closing a feature discards its local UI state and
        schedules cleanup of subscriptions and timers. Reopening rebuilds it.
        Remote Desktop keeps registry-owned sessions while retiring its view callbacks.
        A start-up tab that was never built just leaves the tab bar.
        """
        if not self._drop_unbuilt(key):
            self.tab_registry.close(key)

    def _detach_closed_tab(self, page: QWidget) -> None:
        """Remove a closed page before its deferred Qt destruction."""
        index = self.tabs.indexOf(page)
        if index != -1:
            self.tabs.removeTab(index)
        self.tabs_changed.emit()

    def _translate(self, key: str) -> str:
        return language_wrapper.translate(key, key)

    def retranslate(self) -> None:
        """Relabel tab titles and propagate into every child tab."""
        self.tabs.retranslate()
        self.details.retranslate()
        self.run_status.retranslate()
        for index in range(self.tabs.count()):
            area = self.tabs.scroll_area(index)
            if isinstance(area, PageScrollArea):
                area.command_bar().retranslate()
        if self._home is not None:
            index = self.tabs.indexOf(self._home)
            if index != -1:
                self.tabs.setTabText(index, language_wrapper.translate(self._home_title_key, self._home_title_key))
        for entry in self.tab_registry.entries:
            stand_in = self._unbuilt.get(entry.key)
            if stand_in is None and not self._is_built(entry):
                continue
            index = self.tabs.indexOf(stand_in if stand_in is not None else entry.widget)
            if index != -1:
                self.tabs.setTabText(
                    index, language_wrapper.translate(entry.title_key, entry.title_key),
                )
        TranslatableMixin.retranslate(self)
        self._retranslate_pages()

    def _retranslate_pages(self) -> None:
        """Re-read each built page's shared surfaces, then call its own ``retranslate`` if it has one."""
        for entry in self._built_entries():
            if entry.widget is self:
                continue
            retranslate_surfaces(entry.widget)
            retranslate_fields(entry.widget)
            callback = getattr(entry.widget, "retranslate", None)
            if callable(callback):
                try:
                    callback()
                except (RuntimeError, AttributeError):
                    continue
