"""Top-level window: menu bar, feature home page, tabbed workspace, themes, live language switching."""
import sys
from typing import Any, cast

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QMainWindow, QMenu, QMessageBox, QToolButton,
)

from je_auto_control.gui.language_wrapper.english import english_word_dict
from je_auto_control.gui.language_wrapper.multi_language_wrapper import (
    language_wrapper,
)
from je_auto_control.gui.adaptive.glyphs import glyph_icon
from je_auto_control.gui._i18n_helpers import caption
from je_auto_control.gui.adaptive_window import AdaptiveWindowLayout
from je_auto_control.gui.command_palette import CommandPalette, PaletteItem
from je_auto_control.gui.engine_switches import ENGINE_KEYS, EngineSwitches
from je_auto_control.gui.main_widget import AutoControlGUIWidget
from je_auto_control.gui.navigation import FeatureHome
from je_auto_control.gui.tab_registry import TAB_CATEGORIES
from je_auto_control.gui.theme import (
    THEMES, apply_theme, font_rule, prepare_application, theme_named, type_scale_rules,
)
from je_auto_control.gui.workspace_session import WorkspaceSession
from je_auto_control.gui.workspace_settings import WorkspacePreferences, default_settings
from je_auto_control.utils.config_sync.contract import ConfigSyncError
from je_auto_control.utils.config_sync.workspace_preferences import _DEFAULTS, _validate_workspace_record
from je_auto_control.utils.rbac.policy import authorize_command


def _t(key: str, default: str = "") -> str:
    return language_wrapper.translate(key, default or key)


_TEXT_SIZE_PRESETS = (
    ("menu_view_text_auto", "Auto", 0),
    ("menu_view_text_small", "Small", 10),
    ("menu_view_text_normal", "Normal", 12),
    ("menu_view_text_large", "Large", 14),
    ("menu_view_text_xlarge", "Extra Large", 16),
    ("menu_view_text_xxlarge", "Huge", 20),
)


_THEME_LABELS = {
    "dark": ("menu_view_theme_dark", "Dark"),
    "light": ("menu_view_theme_light", "Light"),
}


class AutoControlGUIUI(QMainWindow):
    """Main window: menu bar and AutoControlGUIWidget (which owns the tabs), led by the feature home page."""

    def __init__(self, *, settings: QSettings | None = None) -> None:
        super().__init__()
        self._settings = settings if settings is not None else default_settings()
        preferences = WorkspacePreferences.load(self._settings)
        # Kept and saved back unchanged: the docked feature list they sized is
        # gone, but they are still part of the synced preference set.
        self._navigation_visible = preferences.navigation_visible
        self._navigation_width = preferences.navigation_width
        self.app_id = _t("application_name", "AutoControlGUI")
        if sys.platform in ["win32", "cygwin", "msys"]:
            from ctypes import windll  # type: ignore[attr-defined]  # reason: win32-only ctypes
            windll.shell32.SetCurrentProcessExplicitAppUserModelID(self.app_id)

        self.session = WorkspaceSession(self._settings, self)
        self.engines = EngineSwitches(self)
        self._user_font_pt: int = preferences.font_pt  # 0 means auto-detect from screen
        self._theme_name: str = preferences.theme
        # The theme's style sheet is kept so _apply_font_pt can append the
        # font rule instead of replacing (and thereby wiping) the theme.
        self._theme_stylesheet: str = apply_theme(self, theme_named(self._theme_name))

        self.setWindowTitle(_t("application_name", "AutoControlGUI"))
        self.resize(1280, 800)

        self.auto_control_gui_widget = AutoControlGUIWidget(parent=self)
        self.setCentralWidget(self.auto_control_gui_widget)
        self._build_home()
        remembered = self.session.open_tabs()
        if remembered is not None:
            self.auto_control_gui_widget.restore_tabs(remembered)
        # Apply font and type-scale rules after the central widget and home page
        # exist so Qt evaluates QLabel[role=...] and #FeatureHomeBrand selectors
        # against the constructed widgets on first show instead of falling back
        # to the default 9pt application font until theme/size is toggled.
        self._apply_font_pt(self._user_font_pt)

        self._view_menu: QMenu | None = None
        self._actions_menu: QMenu | None = None
        self._recent_menu: QMenu | None = None
        self._engine_actions: dict[str, QAction] = {}
        self._tab_actions: list[QAction] = []
        self._build_menu_bar()
        self.auto_control_gui_widget.tabs_changed.connect(self._rebuild_tabs_menu)
        self.auto_control_gui_widget.tabs_changed.connect(self._refresh_home)
        self.auto_control_gui_widget.tabs_changed.connect(self._rebuild_actions_menu)
        self.auto_control_gui_widget.current_tab_changed.connect(
            self._rebuild_actions_menu,
        )
        language_wrapper.add_listener(self._on_language_changed)
        # Left registered, a language switch after the window was destroyed
        # called into the deleted C++ object.
        listener = self._on_language_changed
        self.destroyed.connect(lambda *_args: language_wrapper.remove_listener(listener))

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802  # reason: Qt override
        """Save workspace preferences when this window closes."""
        super().closeEvent(event)
        if event.isAccepted():
            for key, value in (
                ("theme", self._theme_name), ("font_pt", self._user_font_pt),
                ("navigation_visible", self._navigation_visible),
                ("navigation_width", self._navigation_width),
            ):
                self._settings.setValue(f"workspace/{key}", value)
            self.session.save_tabs(self.auto_control_gui_widget.open_tab_keys())
            self._settings.sync()

    # --- home page -------------------------------------------------------------

    def _build_home(self) -> None:
        """Pin the feature home page in front of the tabs and own the window-wide shortcuts."""
        workspace = self.auto_control_gui_widget
        self.feature_home = FeatureHome()
        self.feature_home.feature_activated.connect(workspace.activate_tab)
        self.feature_home.script_chosen.connect(workspace.open_script_file)
        self.feature_home.open_script_requested.connect(self._on_open_script)
        self.feature_home.panels.engines.bind(self.engines)
        self.session.recent_changed.connect(self._refresh_recent)
        self.engines.changed.connect(self._on_engines_changed)
        self.engines.failed.connect(self._on_engine_failed)
        self.palette_dialog = CommandPalette(self)
        self.palette_dialog.chosen.connect(self._on_palette_choice)
        workspace.set_home_page(self.feature_home, "home_tab")
        self._adaptive = AdaptiveWindowLayout(self, workspace)
        # Owned by the window, not by a menu: the menu bar is rebuilt on every
        # language switch, and a shortcut on a per-menu action would be
        # registered once more each time.
        self._search_action = QAction(self)
        self._search_action.setShortcut(QKeySequence("Ctrl+K"))
        self._search_action.triggered.connect(self._open_search)
        self.addAction(self._search_action)
        self._home_action = QAction(self)
        self._home_action.setShortcut(QKeySequence("Alt+Home"))
        self._home_action.triggered.connect(workspace.show_home)
        self.addAction(self._home_action)
        self._close_tab_action = QAction(self)
        self._close_tab_action.setShortcut(QKeySequence("Ctrl+W"))
        self._close_tab_action.triggered.connect(workspace.close_current_tab)
        self.addAction(self._close_tab_action)
        self._details_action = QAction(self)
        self._details_action.setCheckable(True)
        self._details_action.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self._details_action.toggled.connect(workspace.set_details_visible)
        workspace.details_visibility_changed.connect(self._details_action.setChecked)
        self.addAction(self._details_action)
        # The details toggle sits at the end of the tab bar at every width.
        self._details_button = QToolButton()
        self._details_button.setObjectName("WorkspaceCornerButton")
        self._details_button.setAutoRaise(True)
        self._details_button.setDefaultAction(self._details_action)
        workspace.add_corner_widget(self._details_button)
        self._set_glyph_colour(theme_named(self._theme_name).text)
        self._refresh_home()
        self._refresh_recent()

    def _refresh_home(self) -> None:
        self.feature_home.set_entries(self.auto_control_gui_widget.list_registered_tabs(), TAB_CATEGORIES)

    def _open_search(self) -> None:
        """Ctrl+K: the home page's own search box while it is on screen, else the palette over the page."""
        workspace = self.auto_control_gui_widget
        if workspace.tabs.currentWidget() is self.feature_home:
            self.feature_home.focus_search()
        else:
            self.palette_dialog.open_with(self._palette_items())

    def _palette_items(self) -> list[PaletteItem]:
        """The current page's commands, then every feature."""
        workspace = self.auto_control_gui_widget
        tabs = workspace.list_registered_tabs()
        current = next((tab["title"] for tab in tabs if tab["key"] == workspace.current_tab_key()), "")
        items = [PaletteItem("command", key, _t(key, key), current, english_word_dict.get(key, ""))
                 for key, _handler in workspace.current_tab_menu_actions()]
        labels = {category: _t(title_key, default) for category, title_key, default in TAB_CATEGORIES}
        items.extend(PaletteItem("feature", tab["key"], tab["title"], labels.get(tab["category"], ""),
                                 f"{tab['subtitle']} {tab['keywords']}") for tab in tabs)
        return items

    def _on_palette_choice(self, kind: str, key: str) -> None:
        workspace = self.auto_control_gui_widget
        if kind == "feature":
            workspace.activate_tab(key)
            return
        for name, handler in workspace.current_tab_menu_actions():
            if name == key:
                handler()
                return

    # --- recent scripts and background engines ---------------------------------

    def _refresh_recent(self) -> None:
        self.feature_home.panels.recent.set_paths(self.session.recent_scripts())

    def _fill_recent_menu(self) -> None:
        """Rebuild File > Open Recent as it opens, so files deleted meanwhile are not offered."""
        menu = self._recent_menu
        if menu is None:
            return
        menu.clear()
        paths = self.session.recent_scripts()
        for path in paths:
            action = menu.addAction(caption(path))
            action.setData(path)
            action.triggered.connect(self._on_recent_action)
        if not paths:
            menu.addAction(_t("menu_file_recent_none", "(No recent scripts)")).setEnabled(False)
            return
        menu.addSeparator()
        menu.addAction(_t("menu_file_recent_clear", "Clear this list"), self.session.clear_recent)

    def _on_recent_action(self) -> None:
        action = self.sender()
        if isinstance(action, QAction):
            self.auto_control_gui_widget.open_script_file(str(action.data()))

    def _on_engines_changed(self) -> None:
        """An engine started or stopped: its tab, the menu and the home page show it."""
        self.auto_control_gui_widget.sync_engine_tabs()
        self._sync_engine_actions()

    def _sync_engine_actions(self) -> None:
        self.feature_home.panels.engines.refresh()
        for key, action in self._engine_actions.items():
            action.setChecked(self.engines.running(key))
            action.setEnabled(not self.engines.busy(key))

    def _on_engine_failed(self, reason: str) -> None:
        QMessageBox.warning(self, _t("gui_error_title"), reason)

    def _set_glyph_colour(self, colour: str) -> None:
        self._details_action.setIcon(glyph_icon("details", colour))
        self.feature_home.set_glyph_colour(colour)

    # --- menu construction ---------------------------------------------------

    def _build_menu_bar(self) -> None:
        bar = self.menuBar()
        bar.clear()
        bar.addMenu(self._build_file_menu())
        bar.addMenu(self._build_actions_menu())
        bar.addMenu(self._build_view_menu())
        bar.addMenu(self._build_tools_menu())
        bar.addMenu(self._build_language_menu())
        bar.addMenu(self._build_help_menu())

    def _build_actions_menu(self) -> QMenu:
        """Per-tab command menu: the active tab's operations live here
        instead of as buttons inside the tab."""
        self._actions_menu = QMenu(_t("menu_actions", "Actions"), self)
        self._rebuild_actions_menu()
        return self._actions_menu

    def _rebuild_actions_menu(self) -> None:
        if self._actions_menu is None:
            return
        self._actions_menu.clear()
        entries = self.auto_control_gui_widget.current_tab_menu_actions()
        if not entries:
            placeholder = QAction(
                _t("menu_actions_none", "(No actions on this tab)"), self,
            )
            placeholder.setEnabled(False)
            self._actions_menu.addAction(placeholder)
            return
        for label_key, handler in entries:
            self._actions_menu.addAction(caption(_t(label_key, label_key)), handler)

    def _build_file_menu(self) -> QMenu:
        menu = QMenu(_t("menu_file", "File"), self)
        open_action = QAction(_t("menu_file_open_script", "Open Script..."), self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self._on_open_script)
        menu.addAction(open_action)
        self._recent_menu = menu.addMenu(_t("menu_file_recent", "Open Recent"))
        self._recent_menu.aboutToShow.connect(self._fill_recent_menu)
        menu.addSeparator()
        self._close_tab_action.setText(_t("close_tab", "Close tab"))
        menu.addAction(self._close_tab_action)
        menu.addSeparator()
        exit_action = QAction(_t("menu_file_exit", "Exit"), self)
        exit_action.triggered.connect(self.close)
        menu.addAction(exit_action)
        return menu

    def _build_view_menu(self) -> QMenu:
        menu = QMenu(_t("menu_view", "View"), self)
        self._home_action.setText(_t("home_tab", "Home"))
        menu.addAction(self._home_action)
        self._search_action.setText(_t("menu_view_search", "Search Features..."))
        menu.addAction(self._search_action)
        self._details_action.setText(_t("workspace_details_title", "Execution details"))
        self._details_action.setToolTip(self._details_action.text())
        menu.addAction(self._details_action)
        tabs_menu = menu.addMenu(_t("menu_view_tabs", "Tabs"))
        self._view_menu = tabs_menu
        self._rebuild_tabs_menu()
        menu.addSeparator()
        theme_menu = menu.addMenu(_t("menu_view_theme", "Theme"))
        self._build_theme_menu(theme_menu)
        text_menu = menu.addMenu(_t("menu_view_text_size", "Text Size"))
        self._build_text_size_menu(text_menu)
        return menu

    def _build_theme_menu(self, menu: QMenu) -> None:
        group = QActionGroup(menu)
        group.setExclusive(True)
        for name in THEMES:
            label_key, default_label = _THEME_LABELS.get(name, (name, name.title()))
            action = QAction(_t(label_key, default_label), menu, checkable=True)
            action.setData(name)
            action.setChecked(name == self._theme_name)
            action.triggered.connect(self._on_theme_selected)
            group.addAction(action)
            menu.addAction(action)

    def _on_theme_selected(self) -> None:
        action = self.sender()
        if isinstance(action, QAction) and action.data():
            self.set_theme(str(action.data()))

    def set_theme(self, name: str) -> None:
        """Switch to the theme called ``name`` (``dark`` or ``light``), keeping the text size."""
        tokens = theme_named(name)
        self._theme_name = tokens.name
        # One style sheet with the font rules already appended: setting the theme
        # and then the font restyled every widget on every open page twice.
        point_size = self._user_font_pt if self._user_font_pt > 0 else self._detect_auto_font_pt()
        self._theme_stylesheet = apply_theme(self, tokens, point_size=point_size)
        self._set_glyph_colour(tokens.text)

    def apply_workspace_preferences(self, values: dict[str, object]) -> None:
        """Explicitly apply all four canonical preferences on the GUI thread; persist through normal window close."""
        if set(values) != set(_DEFAULTS):
            raise ConfigSyncError('applying workspace preferences requires all four supported keys')
        for key, value in values.items():
            _validate_workspace_record(key, {'value': value})
        self._user_font_pt = cast(int, values['font_pt'])
        self.set_theme(cast(str, values['theme']))
        self._navigation_width = cast(int, values['navigation_width'])
        self._navigation_visible = cast(bool, values['navigation_visible'])
        for action in self.findChildren(QAction):
            data = action.data()
            if not action.isCheckable():
                continue
            if isinstance(data, str) and data in THEMES:
                action.setChecked(data == self._theme_name)
            elif isinstance(data, int) and not isinstance(data, bool) and data in {0, 10, 12, 14, 16, 20}:
                action.setChecked(data == self._user_font_pt)

    def import_sync_script(self, actions: list[object], source_path: str) -> None:
        """Open one explicitly loaded native script snapshot in Builder without invoking Run."""
        authorize_command('AC_sync_profile_load')
        self.auto_control_gui_widget.activate_tab('script_builder')
        builder = self.auto_control_gui_widget.tab_registry.open('script_builder')
        from je_auto_control.gui.script_builder.builder_tab import ScriptBuilderTab
        if not isinstance(builder, ScriptBuilderTab):
            raise TypeError(f"the script_builder tab is a {type(builder).__name__}")
        builder.import_sync_script(actions, source_path)

    def _rebuild_tabs_menu(self) -> None:
        view_menu = self._view_menu
        if view_menu is None:
            return
        # clear() only detaches: the submenus (and, parented to them, their
        # actions) stayed alive, 51 more actions and a menu per rebuild.
        for submenu in view_menu.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly):
            submenu.deleteLater()
        view_menu.clear()
        self._tab_actions = []
        entries_by_cat: dict[str, list[dict[str, Any]]] = {}
        for entry in self.auto_control_gui_widget.list_registered_tabs():
            entries_by_cat.setdefault(entry["category"], []).append(entry)
        for cat_key, title_key, default in TAB_CATEGORIES:
            entries = entries_by_cat.pop(cat_key, [])
            if entries:
                self._add_category_submenu(view_menu, _t(title_key, default), entries)
        for cat_key, entries in entries_by_cat.items():
            if entries:
                self._add_category_submenu(view_menu, cat_key.title(), entries)

    def _add_category_submenu(self, view_menu: QMenu, label: str, entries: list[dict[str, Any]]) -> None:
        sub = view_menu.addMenu(label)
        for entry in entries:
            action = QAction(entry["title"], sub, checkable=True)
            action.setChecked(entry["visible"])
            action.setData(entry["key"])
            action.toggled.connect(self._on_tab_action_toggled)
            sub.addAction(action)
            self._tab_actions.append(action)

    def _build_text_size_menu(self, menu: QMenu) -> None:
        group = QActionGroup(menu)
        group.setExclusive(True)
        for label_key, default_label, pt in _TEXT_SIZE_PRESETS:
            action = QAction(_t(label_key, default_label), menu, checkable=True)
            action.setData(pt)
            action.setChecked(pt == self._user_font_pt)
            action.triggered.connect(self._on_text_size_selected)
            group.addAction(action)
            menu.addAction(action)

    def _detect_auto_font_pt(self) -> int:
        screen = QApplication.primaryScreen()
        if screen is None:
            return 12
        height = screen.geometry().height()
        if height >= 2000:
            return 13
        if height >= 1300:
            return 11
        return 10

    def _apply_font_pt(self, pt: int) -> None:
        """Apply the font size on top of the active theme stylesheet.

        The theme lives in this window's stylesheet, so the font rule is
        appended rather than assigned — assigning would replace (and wipe) the
        theme on startup and on every text-size change. The font family is
        the theme's; only the size is set here.
        """
        effective = pt if pt > 0 else self._detect_auto_font_pt()
        self.setStyleSheet(f"{self._theme_stylesheet}\n{font_rule(effective)}\n{type_scale_rules(effective)}")

    def _on_text_size_selected(self) -> None:
        action = self.sender()
        if not isinstance(action, QAction):
            return
        data = action.data()
        self._user_font_pt = int(data) if data is not None else 0
        self._apply_font_pt(self._user_font_pt)

    def _on_tab_action_toggled(self, checked: bool) -> None:
        action = self.sender()
        if not isinstance(action, QAction):
            return
        key = action.data()
        if checked:
            self.auto_control_gui_widget.show_tab(key)
        else:
            self.auto_control_gui_widget.hide_tab(key)

    def _build_tools_menu(self) -> QMenu:
        """A switch per background engine, read again each time the menu opens."""
        menu = QMenu(_t("menu_tools", "Tools"), self)
        self._engine_actions = {}
        for key in ENGINE_KEYS:
            action = menu.addAction(_t(f"menu_tools_{key}", key.title()))
            action.setCheckable(True)
            action.setData(key)
            action.triggered.connect(self._on_engine_action)
            self._engine_actions[key] = action
        menu.aboutToShow.connect(self._sync_engine_actions)
        return menu

    def _on_engine_action(self, checked: bool) -> None:
        action = self.sender()
        if isinstance(action, QAction):
            self.engines.switch(str(action.data()), checked)
            self._sync_engine_actions()

    def _build_language_menu(self) -> QMenu:
        menu = QMenu(_t("menu_language", "Language"), self)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for lang in language_wrapper.available_languages:
            action = QAction(lang.replace("_", " "), menu, checkable=True)
            action.setData(lang)
            action.setChecked(lang == language_wrapper.language)
            action.triggered.connect(self._on_language_selected)
            group.addAction(action)
            menu.addAction(action)
        return menu

    def _build_help_menu(self) -> QMenu:
        menu = QMenu(_t("menu_help", "Help"), self)
        menu.addAction(
            _t("menu_help_about", "About AutoControlGUI"), self._on_about,
        )
        return menu

    # --- actions -------------------------------------------------------------

    def _on_open_script(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, _t("menu_file_open_script", "Open Script"), "", "JSON (*.json)",
        )
        if path:
            self.auto_control_gui_widget.open_script_file(path)

    def _on_language_selected(self) -> None:
        action = self.sender()
        if not isinstance(action, QAction):
            return
        language_wrapper.reset_language(action.data())

    def _on_language_changed(self, language: str) -> None:
        self.session.save_language(language)
        self.setWindowTitle(_t("application_name", "AutoControlGUI"))
        self.auto_control_gui_widget.retranslate()
        self.feature_home.retranslate()
        self._refresh_home()
        self._build_menu_bar()

    def _on_about(self) -> None:
        QMessageBox.about(
            self, _t("menu_help_about", "About"),
            "AutoControlGUI — cross-platform automation framework.",
        )


if "__main__" == __name__:
    app = QApplication(sys.argv)
    prepare_application(app)
    window = AutoControlGUIUI()
    window.show()
    sys.exit(app.exec())
