"""The top of the home page: where to start, the scripts used last, and the background engines."""
import os
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    widgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    return widgets.QApplication.instance() or widgets.QApplication([])


class _Engine:
    def __init__(self):
        self.is_running, self.refuse = False, False

    def start(self):
        if self.refuse:
            raise RuntimeError("no display")
        self.is_running = True

    def stop(self):
        self.is_running = False


@pytest.fixture
def engines(qapp, monkeypatch):
    from je_auto_control.gui import engine_switches
    fakes = {key: _Engine() for key in engine_switches.ENGINE_KEYS}
    monkeypatch.setattr(engine_switches, "engine", fakes.__getitem__)
    switches = engine_switches.EngineSwitches()
    yield types.SimpleNamespace(switches=switches, fakes=fakes)
    switches.deleteLater()


def _wait(qapp, condition):
    from PySide6.QtCore import QElapsedTimer
    clock = QElapsedTimer()
    clock.start()
    while not condition() and clock.elapsed() < 5000:
        qapp.processEvents()
    return condition()


ENTRIES = [
    {"key": "email_triggers", "title": "Email Triggers", "category": "automate", "visible": False,
     "subtitle": "Run a script when a message arrives.", "keywords": "inbox"},
    {"key": "ocr", "title": "OCR Reader", "category": "find", "visible": False,
     "subtitle": "Read text, such as an email, off the screen.", "keywords": ""},
]
CATEGORIES = (("find", "nav_cat_find", "Find on screen"), ("automate", "nav_cat_automate", "Run automatically"))


@pytest.fixture
def home(qapp):
    from je_auto_control.gui.navigation import FeatureHome
    page = FeatureHome()
    page.set_entries(ENTRIES, CATEGORIES)
    page.resize(1200, 700)
    page.show()
    qapp.processEvents()
    yield page
    page.close()
    page.deleteLater()


def test_the_start_links_open_a_feature_or_ask_for_a_file(home):
    opened, asked = [], []
    home.feature_activated.connect(opened.append)
    home.open_script_requested.connect(lambda: asked.append(True))
    for what in ("record", "script_builder", "remote_desktop", "open_script"):
        home.panels.start.buttons[what].click()
    assert opened == ["record", "script_builder", "remote_desktop"]
    assert asked == [True]


def test_a_recent_script_opens_by_its_full_path(home, tmp_path):
    chosen = []
    home.script_chosen.connect(chosen.append)
    first, second = tmp_path / "a" / "login.json", tmp_path / "b" / "login.json"
    recent = home.panels.recent
    recent.set_paths([str(first), str(second)])
    assert [button.text() for button in recent.buttons] == ["a/login.json", "b/login.json"], "same name, told apart"
    assert recent.empty.isHidden()
    recent.buttons[1].click()
    assert chosen == [str(second)]
    recent.set_paths([])
    assert not recent.empty.isHidden()
    assert all(button.isHidden() for button in recent.buttons)


def test_enter_opens_the_feature_named_before_one_that_only_mentions_the_word(home):
    opened = []
    home.feature_activated.connect(opened.append)
    home.search.setText("email")
    assert sorted(home.visible_keys()) == ["email_triggers", "ocr"]
    home.activate_first_match()
    assert opened == ["email_triggers"], "the OCR card comes first but only its description says email"
    home.search.setText("inbox")
    assert home.visible_keys() == ["email_triggers"]


def test_a_switch_starts_and_stops_its_engine(home, engines, qapp):
    panel = home.panels.engines
    panel.bind(engines.switches)
    box = panel.switches["scheduler"]
    assert not box.isChecked()
    box.click()
    assert engines.fakes["scheduler"].is_running
    assert box.isChecked()
    box.click()
    assert _wait(qapp, lambda: not engines.switches.busy("scheduler"))
    assert not engines.fakes["scheduler"].is_running
    assert not box.isChecked()
    assert box.isEnabled()


def test_an_engine_that_cannot_start_says_why_and_stays_off(home, engines):
    reasons = []
    engines.switches.failed.connect(reasons.append)
    home.panels.engines.bind(engines.switches)
    engines.fakes["hotkeys"].refuse = True
    box = home.panels.engines.switches["hotkeys"]
    box.click()
    assert reasons == ["no display"]
    assert not box.isChecked()


def test_the_switches_catch_up_when_the_home_page_comes_back(home, engines, qapp):
    home.panels.engines.bind(engines.switches)
    home.hide()
    engines.fakes["triggers"].is_running = True       # its own page started it
    home.show()
    qapp.processEvents()
    assert home.panels.engines.switches["triggers"].isChecked()
