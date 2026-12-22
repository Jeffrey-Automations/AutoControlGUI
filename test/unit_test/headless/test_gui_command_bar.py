"""A page's commands are buttons above it: the main one filled, what does not fit under More."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    widgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.fixture
def shell(qapp):
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

    from je_auto_control.gui.tab_registry import TabRegistry
    from je_auto_control.gui.workspace import WorkspaceShell

    def page(text):
        widget = QWidget()
        QVBoxLayout(widget).addWidget(QLabel(text))
        return widget

    ran = []
    shell = WorkspaceShell(TabRegistry([]))
    shell._add_tab("one", "tab_record", page("one"), category="script", default_visible=True,
                   actions=[("start_record", lambda: ran.append("start")), ("stop_record", lambda: ran.append("stop")),
                            ("task_stop", lambda: ran.append("task_stop"))], primary="stop_record")
    shell._add_tab("two", "tab_script", page("two"), category="script", default_visible=True,
                   actions=[], primary=None)
    shell.ran = ran
    shell.resize(900, 500)
    shell.show()
    qapp.processEvents()
    yield shell
    shell.close()
    shell.deleteLater()


def _bar(qapp, commands, width, **kwargs):
    """A bar inside a host, as in the window: a top-level one could not be made narrower than its buttons."""
    from PySide6.QtWidgets import QWidget

    from je_auto_control.gui.adaptive.command_bar import CommandBar
    host = QWidget()
    host.resize(2000, 60)
    bar = CommandBar(host)
    bar.host = host
    bar.set_commands(commands, **kwargs)
    bar.resize(width, 48)
    bar.show()
    host.show()
    qapp.processEvents()
    return bar


def _shown(bar):
    return [button.text() for button in bar.buttons if button.isVisible()]


def test_the_main_command_leads_and_is_the_only_filled_one(qapp):
    ran = []
    bar = _bar(qapp, [(f"command {n}", lambda n=n: ran.append(n)) for n in range(3)], 900, primary="command 1")
    assert _shown(bar) == ["command 1", "command 0", "command 2"]
    assert [button.property("role") for button in bar.buttons] == ["primary", None, None]
    assert "Ctrl+Enter" in bar.buttons[0].toolTip()
    bar.buttons[1].click()
    assert bar.run_primary()
    assert ran == [0, 1]
    assert not bar.more.isVisible()
    bar.host.deleteLater()


def test_what_does_not_fit_goes_under_more_and_comes_back(qapp):
    ran = []
    commands = [(f"a longer command {n}", lambda n=n: ran.append(n)) for n in range(9)]
    bar = _bar(qapp, commands, 1600)
    from je_auto_control.gui.adaptive.command_bar import MAX_SHOWN
    assert len(_shown(bar)) == MAX_SHOWN, "a longer row reads as a wall, however wide"
    bar.resize(420, 48)
    qapp.processEvents()
    few = len(_shown(bar))
    assert 1 <= few < MAX_SHOWN
    rest = bar.more.menu().actions()
    assert [action.data() for action in rest] == [key for key, _ in commands[few:]]
    rest[-1].trigger()
    assert ran == [8]
    bar.resize(60, 48)
    qapp.processEvents()
    assert len(_shown(bar)) == 1, "the main command always stays"
    bar.resize(1600, 48)
    qapp.processEvents()
    assert len(_shown(bar)) == MAX_SHOWN
    bar.host.deleteLater()


def test_new_handlers_for_the_same_commands_are_the_ones_that_run(qapp):
    ran = []
    bar = _bar(qapp, [("go", lambda: ran.append("old"))], 400)
    button = bar.buttons[0]
    bar.set_commands([("go", lambda: ran.append("new"))])
    assert bar.buttons == [button], "nothing is rebuilt, so the button keeps its focus"
    button.click()
    assert ran == ["new"]
    assert not bar.run("absent")
    bar.set_commands([])
    assert not bar.has_commands
    assert not bar.run_primary()
    bar.host.deleteLater()


def test_a_command_already_offered_inside_a_field_is_left_out(qapp):
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget

    from je_auto_control.gui.adaptive.command_bar import COMMAND_KEY, inline_commands
    page = QWidget()
    field = QLineEdit()
    QVBoxLayout(page).addWidget(field)
    action = QAction(field)
    action.setProperty(COMMAND_KEY, "browse")
    field.addAction(action, QLineEdit.ActionPosition.TrailingPosition)
    assert set(inline_commands(page)) == {"browse"}
    page.deleteLater()


def test_the_bar_takes_its_height_from_the_page_and_only_where_there_are_commands(shell, qapp):
    shell.activate_tab("one")
    qapp.processEvents()
    bar = shell.command_bar()
    assert bar.isVisible()
    assert [key for key, _ in bar.commands()] == ["stop_record", "start_record"], "the window has its own Stop"
    index = shell.tabs.currentIndex()
    area = shell.tabs.scroll_area(index)
    assert area.viewport().geometry().top() == bar.height()
    assert bar.width() == area.width()
    shell.activate_tab("two")
    qapp.processEvents()
    area = shell.tabs.scroll_area(shell.tabs.currentIndex())
    assert not shell.command_bar() or not shell.command_bar().isVisible()
    assert area.viewport().geometry().top() == 0


def test_ctrl_enter_runs_the_main_command_of_the_page_on_screen(shell):
    shell.activate_tab("one")
    assert shell.run_primary_command()
    assert shell.ran == ["stop"]
    shell.activate_tab("two")
    assert not shell.run_primary_command()
    assert shell.ran == ["stop"]


def test_a_closed_tab_leaves_no_command_behind(shell, qapp):
    shell.activate_tab("one")
    bar = shell.command_bar()
    shell.close_tab("one")
    assert not bar.has_commands


def test_a_language_switch_renames_the_buttons(qapp):
    from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
    before = language_wrapper.language
    bar = _bar(qapp, [("start_record", lambda: None)], 400)
    english = bar.buttons[0].text()
    try:
        language_wrapper.reset_language("Japanese")
        bar.retranslate()
        assert bar.buttons[0].text() != english
    finally:
        language_wrapper.reset_language(before)
        bar.host.deleteLater()
