"""Theme tokens, the home page's category cards and search, and the window that hosts both."""
import json
import os
import pathlib
import re
import subprocess  # nosec B404  # reason: runs this file's own probe with a fixed argv
import sys

import pytest

from je_auto_control.gui.tab_registry import TAB_SPECS
from je_auto_control.gui.theme import (
    DARK, DEFAULT_THEME, LIGHT, THEMES, build_stylesheet, font_rule, theme_named,
)

CATEGORIES = (("core", "menu_view_cat_core", "Core"), ("system", "menu_view_cat_system", "System"))
ENTRIES = [
    {"key": "record", "title": "Record / Playback", "category": "core", "visible": True},
    {"key": "usb_devices", "title": "USB Devices", "category": "system", "visible": False},
    {"key": "usb_browser", "title": "USB Browser", "category": "system", "visible": False},
    {"key": "live_hud", "title": "Live HUD", "category": "detection", "visible": False},
]


# --- theme: no Qt needed -----------------------------------------------------

@pytest.mark.parametrize("tokens", [DARK, LIGHT], ids=lambda tokens: tokens.name)
def test_the_stylesheet_is_complete(tokens):
    sheet = build_stylesheet(tokens)
    assert not re.search(r"\{[a-z_]+\}", sheet), "an unfilled placeholder is left"
    assert sheet.count("{") == sheet.count("}")
    for colour in (tokens.window, tokens.surface, tokens.text, tokens.accent, tokens.border, tokens.selection):
        assert colour in sheet
    assert "#FeatureCard" in sheet
    assert "QTabBar::tab:selected" in sheet


def test_the_two_themes_differ_and_an_unknown_name_falls_back():
    assert set(THEMES) == {"dark", "light"}
    assert build_stylesheet(DARK) != build_stylesheet(LIGHT)
    assert theme_named("light") is LIGHT
    assert theme_named("no-such-theme") is THEMES[DEFAULT_THEME]


def test_the_font_rule_sets_only_the_size():
    assert font_rule(14) == "* { font-size: 14pt; }"


def test_text_contrast_is_readable_in_both_themes():
    def luminance(colour):
        channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    def contrast(first, second):
        high, low = sorted((luminance(first), luminance(second)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    for tokens in (DARK, LIGHT):
        assert contrast(tokens.text, tokens.window) >= 7, tokens.name
        assert contrast(tokens.text, tokens.surface) >= 7, tokens.name
        assert contrast(tokens.text_muted, tokens.surface) >= 4.5, tokens.name
        assert contrast(tokens.accent_text, tokens.accent) >= 4.5, tokens.name


# --- home page cards -----------------------------------------------------------

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    widgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.fixture
def panel(qapp):
    from je_auto_control.gui.navigation import FeatureHome
    home = FeatureHome()
    home.set_entries(ENTRIES, CATEGORIES)
    yield home
    home.deleteLater()


def test_every_entry_is_on_its_category_card(panel):
    assert panel.visible_keys() == ["record", "usb_devices", "usb_browser", "live_hud"]
    assert panel.card_titles() == ["Core", "System", "Detection"]   # an unlisted category comes last
    assert [card.count.text() for card in panel.cards] == ["1", "2", "1"]


def test_an_open_feature_is_marked_on_its_card(panel):
    assert panel.button_for("record").property("open") is True
    assert not panel.button_for("usb_devices").property("open")
    reopened = [dict(entry, visible=entry["key"] == "usb_devices") for entry in ENTRIES]
    button = panel.button_for("usb_devices")
    panel.set_entries(reopened, CATEGORIES)
    assert panel.button_for("usb_devices") is button, "an open-state change updates the cards in place"
    assert button.property("open") is True
    assert not panel.button_for("record").property("open")


def test_search_matches_title_key_and_category(panel):
    assert panel.apply_filter("usb") == 2
    assert panel.visible_keys() == ["usb_devices", "usb_browser"]
    assert panel.card_titles() == ["System"]                    # cards with no match are hidden
    assert panel.cards[1].count.text() == "2"
    assert panel.apply_filter("USB brow") == 1                  # every word, any case
    assert panel.cards[1].count.text() == "1 / 2"
    assert panel.apply_filter("live_hud") == 1                  # the key as written in scripts
    assert panel.apply_filter("system") == 2                    # the category name
    assert panel.apply_filter("") == 4


def test_no_match_shows_the_empty_state_instead_of_blank_cards(panel):
    assert panel.apply_filter("zzz") == 0
    assert panel.cards_area.isHidden()
    assert not panel.empty.isHidden()
    panel.apply_filter("")
    assert not panel.cards_area.isHidden()
    assert panel.empty.isHidden()


def test_return_in_the_search_box_opens_the_first_match(panel):
    chosen = []
    panel.feature_activated.connect(chosen.append)
    panel.search.setText("usb")
    panel.search.returnPressed.emit()
    assert chosen == ["usb_devices"]
    panel.search.setText("zzz")
    panel.search.returnPressed.emit()
    assert chosen == ["usb_devices"]                            # nothing to open


def test_clicking_a_feature_button_opens_it(panel):
    chosen = []
    panel.feature_activated.connect(chosen.append)
    panel.button_for("live_hud").click()
    assert chosen == ["live_hud"]


def test_a_search_survives_the_cards_being_refreshed(panel):
    panel.search.setText("usb")
    panel.set_entries(ENTRIES, CATEGORIES)                      # what a tab opening triggers
    assert panel.visible_keys() == ["usb_devices", "usb_browser"]


def test_the_cards_take_fewer_columns_as_the_page_narrows(panel, qapp):
    from je_auto_control.gui.navigation import CARD_MIN_WIDTH, MAX_COLUMNS, columns_for
    assert columns_for(0) == 1
    assert columns_for(CARD_MIN_WIDTH * 2 + 10) == 2
    assert columns_for(10_000) == MAX_COLUMNS
    panel.resize(CARD_MIN_WIDTH * 3 + 120, 600)
    panel.show()
    qapp.processEvents()
    tops = {card.geometry().top() for card in panel.cards}
    assert len(tops) == 1, "three cards side by side when there is room"
    panel.resize(CARD_MIN_WIDTH + 60, 600)
    qapp.processEvents()
    lefts = {card.geometry().left() for card in panel.cards}
    assert len(lefts) == 1, "one column when narrow"


# --- the window --------------------------------------------------------------
# In a child process: the window builds Remote Desktop and the Script Builder,
# whose native helper threads must not be torn down inside this interpreter.

_PROBE = r"""
import json, os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from je_auto_control.gui.main_window import AutoControlGUIUI
from je_auto_control.gui.tab_registry import TAB_SPECS
from je_auto_control.gui.theme import DARK, LIGHT, font_rule

app = QApplication.instance() or QApplication([])
window = AutoControlGUIUI()
window.show()
app.processEvents()
workspace, navigation = window.auto_control_gui_widget, window.feature_home
report = {"reachable": sorted(navigation.visible_keys()), "registered": sorted(s.key for s in TAB_SPECS)}

navigation.search.setText("variables")
navigation.activate_first_match()
report["opened"] = workspace.current_tab_key()
report["listed_open"] = "variables" in {r["key"] for r in workspace.list_registered_tabs() if r["visible"]}
navigation.search.setText("")
workspace.hide_tab("variables")

report["home_first"] = workspace.tabs.widget(0) is navigation
workspace.activate_tab("record")
window._search_action.trigger()
report["palette"] = [workspace.current_tab_key(), window.palette_dialog.isVisible(),
                     [[item.kind, item.key] for item in window.palette_dialog.shown()[:2]]]
window.palette_dialog.close()
window._home_action.trigger()
report["home_shown_by_shortcut"] = workspace.tabs.currentWidget() is navigation
report["shortcuts"] = [window._search_action.shortcut().toString(), window._home_action.shortcut().toString()]

window._user_font_pt = 14
window.set_theme("light")
report["light"] = LIGHT.window in window.styleSheet() and font_rule(14) in window.styleSheet()
window.set_theme("dark")
report["dark"] = DARK.window in window.styleSheet() and font_rule(14) in window.styleSheet()

# A message box takes its position from its parent's window: every page, the
# closed tab's hidden one included, must stay in this window through a switch.
workspace.show_tab("scheduler")
workspace.hide_tab("scheduler")
pages = [(entry.key, entry.widget) for entry in workspace.tab_registry.entries if entry.built]
outside = []
window.set_theme("light")
for _ in range(5):
    outside += [key for key, page in pages if page.window() is not window]
    app.processEvents()
report["theme_pages"] = sorted(key for key, _page in pages)
report["theme_outside"] = sorted(set(outside))
window._user_font_pt = 0
window._apply_font_pt(0)

before = len(window.actions())
window._on_language_changed("English")
window._on_language_changed("English")
report["actions_before"], report["actions_after"] = before, len(window.actions())
report["placeholder"] = navigation.search.placeholderText()
view = next(a.menu() for a in window.menuBar().actions() if a.menu() is not None
            and window._search_action in a.menu().actions())
report["view_menu"] = [a.text() for a in view.actions() if a.text()]

window.resize(640, 420)
app.processEvents()
window._home_action.trigger()
app.processEvents()
report["small"] = [window.width(), window.height(), workspace.width(), navigation.isVisible()]
sys.stdout.write(json.dumps(report))
sys.stdout.flush()
if sys.platform == "win32":
    # os._exit still runs every DLL's detach on Windows, where Qt's teardown
    # races the helper threads tabs start and can fault (0xC0000005) after the
    # report is written. TerminateProcess ends the process without it.
    import ctypes
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.TerminateProcess(ctypes.c_void_p(kernel32.GetCurrentProcess()), 0)
os._exit(0)
"""


@pytest.fixture(scope="module")
def window():
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    root = pathlib.Path(__file__).resolve().parents[3]
    env = dict(os.environ, PYTHONPATH=str(root), QT_QPA_PLATFORM="offscreen")
    done = subprocess.run([sys.executable, "-c", _PROBE], capture_output=True, text=True,  # nosec B603  # nosemgrep  # reason: fixed argv, no shell
                          timeout=180, env=env, cwd=str(root), check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def test_search_reaches_every_registered_feature(window):
    assert window["reachable"] == window["registered"] == sorted(spec.key for spec in TAB_SPECS)


def test_choosing_a_feature_opens_it_and_marks_it_open(window):
    assert window["opened"] == "variables"
    assert window["listed_open"]


def test_the_home_page_leads_and_its_shortcut_brings_it_back(window):
    assert window["home_first"]
    assert window["home_shown_by_shortcut"]
    assert window["shortcuts"] == ["Ctrl+K", "Alt+Home"]


def test_searching_from_a_page_leaves_it_on_screen_and_lists_its_commands_first(window):
    page, visible, first = window["palette"]
    assert page == "record"
    assert visible
    assert first == [["command", "start_record"], ["command", "stop_record"]]


def test_switching_theme_keeps_the_text_size(window):
    assert window["light"]
    assert window["dark"]


def test_a_theme_switch_keeps_every_page_in_the_window(window):
    """A page parked outside the window for a staged restyle put its message boxes off the window."""
    assert {"variables", "scheduler"} <= set(window["theme_pages"])
    assert window["theme_outside"] == []


def test_rebuilding_the_menus_for_a_language_switch_adds_no_shortcut(window):
    assert window["actions_after"] == window["actions_before"]
    assert window["placeholder"]
    assert window["view_menu"] == ["Home", "Search Features and Commands...", "Execution details",
                                   "Tabs", "Theme", "Text Size"]


def test_a_small_window_gives_the_tabs_the_width_and_keeps_the_features_one_key_away(window):
    width, height, workspace_width, home_visible = window["small"]
    assert (width, height) == (640, 420), "the window refused to shrink"
    assert workspace_width >= 600, "no side panel takes width from the tabs"
    assert home_visible, "Alt+Home shows the home page at any width"
