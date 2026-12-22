"""The window leads with the feature home page and moves the details into a drawer when narrow."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    widgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.fixture
def window_factory(qapp, monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    from je_auto_control.gui import main_widget
    from je_auto_control.gui.main_window import AutoControlGUIUI

    monkeypatch.setattr(main_widget, "TAB_SPECS", tuple(
        spec for spec in main_widget.TAB_SPECS if spec.key in {"record", "variables", "auto_click"}
    ))
    settings = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    windows = []

    def build():
        window = AutoControlGUIUI(settings=settings)
        windows.append(window)
        window.resize(1280, 800)
        window.show()
        qapp.processEvents()
        return window

    yield build, settings
    for window in windows:
        window.close()
        window.deleteLater()


def _resize(qapp, window, width, height=700):
    window.resize(width, height)
    for _ in range(3):
        qapp.processEvents()


def test_a_wide_window_docks_the_details(window_factory, qapp):
    from je_auto_control.gui.adaptive.breakpoints import WidthClass
    build, _settings = window_factory
    window = build()
    layout, shell = window._adaptive, window.auto_control_gui_widget
    assert layout.width_class is WidthClass.EXPANDED
    assert not shell.details_overlay
    shell.set_details_visible(True)
    assert shell.details.parentWidget() is shell._splitter


def test_a_medium_window_opens_details_as_a_drawer(window_factory, qapp):
    build, _settings = window_factory
    window = build()
    shell = window.auto_control_gui_widget
    window._details_action.trigger()
    assert shell.details_visible()
    _resize(qapp, window, 1000)
    assert shell.details_overlay
    assert shell.details_visible(), "the details stay open when they move into the drawer"
    assert shell._details_drawer.content() is shell.details
    shell._details_drawer.close_drawer()      # what Escape and a click on the scrim do
    assert not shell.details_visible()
    assert not window._details_action.isChecked()
    window._details_action.trigger()
    assert shell._details_drawer.is_open
    _resize(qapp, window, 1400)
    assert not shell.details_overlay
    assert shell.details.parentWidget() is shell._splitter
    assert shell.details_visible(), "back in the column, still open"


def test_the_home_page_is_pinned_first_and_has_no_close_button(window_factory, qapp):
    from PySide6.QtWidgets import QTabBar
    build, _settings = window_factory
    window = build()
    shell, home = window.auto_control_gui_widget, window.feature_home
    assert shell.home_page is home
    assert shell.tabs.widget(0) is home
    assert shell.tabs.currentWidget() is home, "the window opens on the home page"
    assert shell.current_tab_key() is None
    for side in (QTabBar.ButtonPosition.LeftSide, QTabBar.ButtonPosition.RightSide):
        assert shell.tabs.tabBar().tabButton(0, side) is None
    assert sorted(home.visible_keys()) == sorted(entry["key"] for entry in shell.list_registered_tabs())


def test_choosing_a_card_opens_its_tab_after_the_home_page(window_factory, qapp):
    build, _settings = window_factory
    window = build()
    shell, home = window.auto_control_gui_widget, window.feature_home
    for entry in shell.list_registered_tabs():
        if entry["visible"]:
            shell.close_tab(entry["key"])
    qapp.processEvents()
    assert shell.tabs.count() == 1, "closing every feature tab leaves the home page"
    home.button_for("variables").click()
    assert shell.current_tab_key() == "variables"
    assert shell.tabs.widget(0) is home
    assert shell.tabs.indexOf(shell.tabs.currentWidget()) == 1
    assert home.button_for("variables").property("open") is True
    window._home_action.trigger()                  # Alt+Home
    assert shell.tabs.currentWidget() is home
    window._search_action.trigger()                # Ctrl+K: the page's own search box
    assert not window.palette_dialog.isVisible()
    assert shell.tabs.currentWidget() is home


def test_a_compact_window_keeps_the_tabs_full_width(window_factory, qapp):
    build, _settings = window_factory
    window = build()
    layout, shell = window._adaptive, window.auto_control_gui_widget
    _resize(qapp, window, 600)
    assert layout.compact
    assert shell.details_overlay
    assert shell.width() >= 560


def test_resizing_near_a_boundary_does_not_flip_back_and_forth(window_factory, qapp):
    from je_auto_control.gui.adaptive.breakpoints import WidthClass
    build, _settings = window_factory
    window = build()
    seen = []
    window._adaptive.width_class_changed.connect(seen.append)
    for width in (1190, 1210, 1185, 1215, 1100):
        _resize(qapp, window, width)
    assert seen == [WidthClass.MEDIUM.value]


def test_the_details_toggle_beside_the_tabs_follows_the_theme(window_factory, qapp):
    from PySide6.QtCore import Qt
    build, _settings = window_factory
    window = build()
    shell = window.auto_control_gui_widget
    button = window._details_button
    assert shell.tabs.cornerWidget(Qt.Corner.TopRightCorner).isAncestorOf(button)
    assert button.defaultAction() is window._details_action
    action = window._details_action
    before = action.icon().pixmap(20, 20).toImage()
    window.set_theme("light")
    after = action.icon().pixmap(20, 20).toImage()
    assert not action.icon().isNull()
    assert before != after
    assert action.toolTip()
    button.click()
    assert shell.details_visible()


def test_a_drawer_closes_on_a_click_beside_its_panel_only(qapp):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QLabel, QWidget
    from je_auto_control.gui.adaptive.overlay import DRAWER_WIDTH, OverlayDrawer
    host = QWidget()
    host.resize(800, 500)
    drawer = OverlayDrawer(host, Qt.Edge.RightEdge, "DetailsOverlay")
    content = QLabel("details")
    drawer.set_content(content)
    closed = []
    drawer.closed.connect(lambda: closed.append(True))
    drawer.open_drawer()
    assert drawer.panel.geometry().width() == DRAWER_WIDTH
    assert drawer.panel.geometry().right() == 799

    def click(x):
        point = QPointF(QPoint(x, 100))
        return QMouseEvent(QMouseEvent.Type.MouseButtonPress, point, point, Qt.MouseButton.LeftButton,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    drawer.mousePressEvent(click(700))
    assert drawer.is_open
    assert not closed
    drawer.mousePressEvent(click(100))
    assert not drawer.is_open
    assert closed == [True]
    drawer.close_drawer()
    assert closed == [True], "closing a closed drawer reports nothing"
    narrow = drawer.panel_rect(300, 200)
    assert narrow.width() == int(300 * 0.85)
    assert narrow.right() == 299
    drawer.set_content(None)
    assert drawer.content() is None
    assert content.parent() is None
    host.deleteLater()
    content.deleteLater()


def test_the_glyphs_draw_on_transparent_ground(qapp):
    from je_auto_control.gui.adaptive.glyphs import GLYPHS, glyph_pixmap
    for name in GLYPHS:
        image = glyph_pixmap(name, "#ff0000", 20, 2.0).toImage()
        assert image.width() == 40
        assert image.pixelColor(0, 0).alpha() == 0
        assert any(image.pixelColor(x, y).red() > 200 and image.pixelColor(x, y).alpha() > 200
                   for x in range(40) for y in range(40)), name


def test_a_page_with_wrapped_text_scrolls_only_below_its_minimum(qapp):
    from PySide6.QtWidgets import QLabel, QPlainTextEdit, QVBoxLayout, QWidget
    from je_auto_control.gui.workspace import ScrollableTabs
    page = QWidget()
    layout = QVBoxLayout(page)
    note = QLabel("A note long enough to wrap onto a second line in a narrow window, as status lines do.")
    note.setWordWrap(True)
    layout.addWidget(note)
    editor = QPlainTextEdit()
    editor.setMinimumHeight(60)
    layout.addWidget(editor, 1)
    tabs = ScrollableTabs()
    tabs.addTab(page, "Page")
    scroll = tabs.scroll_area(0)
    tabs.resize(420, 200)            # shorter than the page's preferred height, taller than its minimum
    tabs.show()
    for _ in range(4):
        qapp.processEvents()
    try:
        assert page.sizeHint().height() > scroll.viewport().height()
        assert scroll.verticalScrollBar().maximum() == 0, "a page that fits its minimum must not scroll"
        assert page.size() == scroll.viewport().size(), "the page fills the viewport"
        tabs.resize(420, 90)         # now below the page's minimum
        for _ in range(4):
            qapp.processEvents()
        assert scroll.verticalScrollBar().maximum() > 0
        assert page.height() >= page.minimumSizeHint().height()
    finally:
        tabs.deleteLater()
