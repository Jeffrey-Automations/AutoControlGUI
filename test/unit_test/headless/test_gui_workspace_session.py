"""The window opens as it was left: language, tabs and recent scripts; Ctrl+K works from any page."""
import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    widgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.fixture
def settings(qapp, tmp_path):
    from PySide6.QtCore import QSettings
    return QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)


@pytest.fixture
def build(qapp, monkeypatch, settings):
    from je_auto_control.gui import main_widget
    from je_auto_control.gui.main_window import AutoControlGUIUI
    monkeypatch.setattr(main_widget, "TAB_SPECS", tuple(
        spec for spec in main_widget.TAB_SPECS if spec.key in {"record", "variables", "auto_click", "script"}
    ))
    windows = []

    def make():
        window = AutoControlGUIUI(settings=settings)
        windows.append(window)
        window.resize(1280, 800)
        window.show()
        qapp.processEvents()
        return window

    yield make
    for window in windows:
        window.close()
        window.deleteLater()


def _script(folder, name):
    path = folder / name
    path.write_text(json.dumps([["AC_screen_size"]]), encoding="utf-8")
    return path


@pytest.mark.parametrize("locale, language", [
    ("zh_TW", "Traditional_Chinese"), ("zh-Hant-HK", "Traditional_Chinese"), ("zh_CN", "Simplified_Chinese"),
    ("ja_JP", "Japanese"), ("en_US", "English"), ("de_DE", "English"), ("C", "English"),
])
def test_the_first_start_is_in_the_systems_language(settings, locale, language):
    from je_auto_control.gui.workspace_session import startup_language
    assert startup_language(settings, locale) == language


def test_a_chosen_language_beats_the_systems_and_an_unknown_one_does_not(settings):
    from je_auto_control.gui.workspace_session import WorkspaceSession, startup_language
    session = WorkspaceSession(settings)
    session.save_language("Japanese")
    assert startup_language(settings, "zh_TW") == "Japanese"
    session.save_language("Klingon")
    assert startup_language(settings, "zh_TW") == "Traditional_Chinese"


def test_recent_scripts_are_newest_first_without_repeats_or_deleted_files(settings, tmp_path):
    from je_auto_control.gui.workspace_session import RECENT_LIMIT, WorkspaceSession
    session = WorkspaceSession(settings)
    paths = [_script(tmp_path, f"s{n}.json") for n in range(RECENT_LIMIT + 2)]
    session.note_script(str(paths[0]))
    assert session.recent_scripts() == [str(paths[0].resolve())], "one entry is read back as a list too"
    for path in paths:
        session.note_script(str(path))
    session.note_script(str(paths[5]))
    recent = session.recent_scripts()
    assert len(recent) == RECENT_LIMIT
    assert recent[:2] == [str(paths[5].resolve()), str(paths[-1].resolve())]
    paths[-1].unlink()
    assert str(paths[-1].resolve()) not in session.recent_scripts()
    session.clear_recent()
    assert session.recent_scripts() == []


def test_the_tabs_left_open_come_back_unbuilt_behind_the_home_page(build, qapp):
    first = build()
    shell = first.auto_control_gui_widget
    for key in list(shell.open_tab_keys()):
        shell.close_tab(key)
    for key in ("variables", "auto_click"):
        shell.activate_tab(key)
    left = shell.open_tab_keys()
    first.close()
    second = build().auto_control_gui_widget
    assert second.open_tab_keys() == left
    assert sorted(left) == ["auto_click", "variables"]
    assert second.current_tab_key() is None, "the window still opens on the home page"
    assert not second._find_entry("variables").built
    assert second.activate_tab("variables")
    qapp.processEvents()
    assert second._find_entry("variables").built
    assert second.current_tab_key() == "variables"


def test_closing_every_tab_is_remembered_too_and_unknown_keys_are_ignored(build, settings):
    settings.setValue("local/open_tabs", [])
    assert build().auto_control_gui_widget.open_tab_keys() == []
    settings.setValue("local/open_tabs", ["variables", "a_tab_from_another_version"])
    assert build().auto_control_gui_widget.open_tab_keys() == ["variables"]


def test_a_script_loaded_on_a_page_joins_the_recent_list_and_its_menu(build, tmp_path, qapp):
    from je_auto_control.gui.workspace_session import script_files
    window, path = build(), _script(tmp_path, "daily.json")
    script_files().used.emit(str(path))
    assert window.feature_home.panels.recent.buttons[0].text() == "daily.json"
    window._fill_recent_menu()
    assert window._recent_menu.actions()[0].data() == str(path.resolve())
    window.session.clear_recent()
    window._fill_recent_menu()
    assert not window._recent_menu.actions()[0].isEnabled()


def test_ctrl_w_closes_the_tab_on_screen_but_never_the_home_page(build):
    window = build()
    shell = window.auto_control_gui_widget
    shell.activate_tab("variables")
    window._close_tab_action.trigger()
    assert "variables" not in shell.open_tab_keys()
    window._home_action.trigger()
    count = shell.tabs.count()
    window._close_tab_action.trigger()
    assert shell.tabs.count() == count


def test_the_tab_menu_closes_the_others(build):
    shell = build().auto_control_gui_widget
    for key in ("variables", "auto_click", "script"):
        shell.activate_tab(key)
    index = shell.tabs.currentIndex()
    menu = shell.tabs.tab_menu(index)
    menu.actions()[1].trigger()
    assert shell.open_tab_keys() == ["script"]
    menu.deleteLater()


def test_the_palette_runs_a_command_of_the_page_and_opens_features_in_any_language(build, qapp):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
    window, before = build(), language_wrapper.language
    shell = window.auto_control_gui_widget
    shell.activate_tab("record")
    palette = window.palette_dialog
    try:
        language_wrapper.reset_language("Japanese")
        window._open_search()
        palette.search.setText("variables")
        assert [item.key for item in palette.shown()][:1] == ["variables"], "the English name works in Japanese"
        palette.accept_current()
        assert shell.current_tab_key() == "variables"
        assert not palette.isVisible()
    finally:
        language_wrapper.reset_language(before)
    ran = []
    shell.activate_tab("record")
    window._open_search()
    assert palette.shown()[0].kind == "command"
    down = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier)
    qapp.sendEvent(palette.search, down)
    assert palette.list.currentRow() == 1
    palette.search.setText("no such thing at all")
    assert palette.shown() == []
    palette.accept_current()
    assert palette.isVisible(), "Enter on nothing does nothing"
    palette.chosen.disconnect(window._on_palette_choice)
    palette.chosen.connect(lambda kind, key: ran.append((kind, key)))
    palette.search.setText("save")
    palette.accept_current()
    assert ran[0][0] == "command"


def test_the_language_menu_choice_is_kept_for_the_next_start(build, settings):
    from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
    from je_auto_control.gui.workspace_session import startup_language
    window, before = build(), language_wrapper.language
    try:
        language_wrapper.reset_language("Simplified_Chinese")
        window._on_language_changed("Simplified_Chinese")
        assert startup_language(settings, "en_US") == "Simplified_Chinese"
    finally:
        language_wrapper.reset_language(before)
