"""The Background Desktop tab with several sessions: the overview, the chosen one, and a batch beside them."""
import base64
import io
import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

from je_auto_control.gui import _background_sessions as overview_module  # noqa: E402
from je_auto_control.gui import background_desktop_tab  # noqa: E402
from je_auto_control.utils.background_desktop import sessions  # noqa: E402
from je_auto_control.utils.executor.run_control import ExecutionStopped, checkpoint, pause  # noqa: E402


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _pump(app, predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    return predicate()


def _png() -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), (10, 90, 30)).save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class _World:
    """The sessions the tab talks to: which are open, how each is, and what was asked of them."""

    def __init__(self):
        self.status = {}
        self.glances, self.closed, self.asked = [], [], []
        self.hold = {}

    def open(self, name=None, mode="hidden", wake=False):
        del name, wake
        made = f"s{len(self.status) + 1}"
        self.status[made] = "ready"
        return {"session": made, "mode": mode}

    def listed(self):
        return [{"session": name, "mode": "hidden", "status": status,
                 "processes": [{"pid": 5, "running": True, "exit_code": None}]}
                for name, status in self.status.items()]

    def glance(self, session, width):
        del width
        self.glances.append(session)
        if session in self.hold:
            self.hold[session].wait(10)
        return {"session": session, "mode": "hidden", "status": self.status.get(session, "ready"), "windows": 1,
                "title": f"Window of {session}", "running": 1, "blank": False, "png_base64": _png()}

    def windows(self, session):
        self.asked.append(("windows", session))
        if ("windows", session) in self.hold:
            self.hold["windows", session].wait(10)
        return [{"window": 77, "title": f"Window of {session}", "class_name": "X", "pid": 5, "rect": [0, 0, 60, 40]}]

    def close(self, session):
        self.closed.append(session)
        self.status.pop(session, None)
        return {"closed": True}


@pytest.fixture
def world(monkeypatch):
    made = _World()
    for name, stand_in in (("open_background_desktop", made.open), ("list_background_desktops", made.listed),
                           ("background_glance", made.glance), ("background_windows", made.windows),
                           ("close_background_desktop", made.close)):
        monkeypatch.setattr(sessions, name, stand_in)
    return made


@pytest.fixture
def tab(qapp, world):
    made = background_desktop_tab.BackgroundDesktopTab()
    yield made
    made.dispose()
    _pump(qapp, lambda: not made._op.busy and not made._batch_op.busy)
    made.deleteLater()


def _act(tab, key):
    dict(tab.menu_actions())[key]()


def _open(qapp, tab, count):
    for _number in range(count):
        before = tab._session
        _act(tab, "bgd_open_btn")
        assert _pump(qapp, lambda seen=before: tab._session != seen and not tab._op.busy)


def test_every_session_is_shown_with_its_state_and_title(qapp, tab, world):
    _open(qapp, tab, 3)
    world.status["s2"] = "stuck"
    overview = tab._overview
    for _turn in range(3):
        overview.turn()
        _pump(qapp, lambda: not any(shown.op.busy for shown in overview._shown.values()))
    texts = {name: shown.item.text() for name, shown in overview._shown.items()}
    assert "Window of s1" in texts["s1"]
    assert texts["s1"].splitlines()[1] != texts["s2"].splitlines()[1]            # ready against not answering
    assert not overview._shown["s1"].item.icon().isNull()
    assert set(world.glances) == {"s1", "s2", "s3"}
    looked = len(world.glances)
    overview.turn()                                                             # nobody's turn again so soon
    assert len(world.glances) == looked


def test_a_look_that_hangs_holds_up_no_other_session(qapp, tab, world, monkeypatch):
    monkeypatch.setattr(overview_module, "LOOK_AGAIN_S", 0.0)
    world.hold["s1"] = threading.Event()
    _open(qapp, tab, 3)
    for _turn in range(6):
        tab._overview.turn()
        _pump(qapp, lambda: not tab._overview._shown["s2"].op.busy and not tab._overview._shown["s3"].op.busy)
    assert world.glances.count("s1") == 1
    assert world.glances.count("s2") >= 2
    assert world.glances.count("s3") >= 2
    world.hold["s1"].set()
    assert _pump(qapp, lambda: not tab._overview._shown["s1"].op.busy)


def test_the_commands_act_on_the_chosen_session_and_a_late_answer_about_another_is_dropped(qapp, tab, world):
    _open(qapp, tab, 2)
    assert tab._session == "s2"
    tab._overview.select("s1")
    assert _pump(qapp, lambda: tab._table.rowCount() == 1 and not tab._op.busy)
    assert tab._table.item(0, 1).text() == "Window of s1"
    world.hold["windows", "s1"] = threading.Event()
    _act(tab, "bgd_refresh_btn")
    assert _pump(qapp, lambda: world.asked[-1] == ("windows", "s1"))
    tab._overview.select("s2")                                                  # while s1's answer is still out
    assert tab._table.rowCount() == 0
    world.hold["windows", "s1"].set()
    assert _pump(qapp, lambda: tab._table.rowCount() == 1 and not tab._op.busy)
    assert tab._table.item(0, 1).text() == "Window of s2"
    _act(tab, "bgd_close_btn")
    assert _pump(qapp, lambda: "s2" in world.closed and "s2" not in tab._overview._shown)
    assert "s1" in world.status


def test_a_session_closed_elsewhere_leaves_the_list_and_the_commands(qapp, tab, world):
    _open(qapp, tab, 1)
    world.status["of-a-script"] = "busy"
    tab._overview.turn()
    assert set(tab._overview._shown) == {"s1", "of-a-script"}
    del world.status["s1"]
    tab._overview.turn()
    assert (set(tab._overview._shown), tab._session) == ({"of-a-script"}, None)
    tab.dispose()
    _pump(qapp, lambda: False, timeout=0.1)
    assert "of-a-script" not in world.closed                                    # not the tab's to close


def test_closing_the_tab_closes_what_it_opened(qapp, tab, world):
    _open(qapp, tab, 2)
    tab.dispose()
    assert _pump(qapp, lambda: sorted(world.closed) == ["s1", "s2"])


# --- the batch ---------------------------------------------------------------

def test_the_dialog_asks_for_the_two_files_and_for_the_record_when_going_on(qapp):
    from je_auto_control.gui._background_batch_dialog import BatchDialog
    dialog = BatchDialog()
    asked = []
    dialog.asked.connect(asked.append)
    ok = dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert not ok.isEnabled()
    dialog._actions.setText("fill.json")
    dialog._rows.setText("people.csv")
    assert ok.isEnabled()
    dialog._only_failed.setChecked(True)
    assert not ok.isEnabled()
    dialog._record.setText("people.jsonl")
    dialog._parallel.setValue(3)
    ok.click()
    assert asked == [{"actions": "fill.json", "rows": "people.csv", "max_parallel": 3, "record_path": "people.jsonl",
                      "only_failed": True}]
    dialog.deleteLater()


SETTINGS = {"actions": "fill.json", "rows": "people.csv", "max_parallel": 2, "record_path": None, "only_failed": False}


class _Report:
    def __init__(self, *errors):
        self.errors = errors

    def to_dict(self):
        failed = sum(1 for error in self.errors if error)
        return {"total": len(self.errors), "failed": failed, "success": not failed, "record_path": None,
                "results": [{"row": row, "passed": not error, "error": error}
                            for row, error in enumerate(self.errors)]}


def test_a_batch_runs_beside_the_tab_and_lists_what_failed(qapp, tab, world, monkeypatch):
    given, go_on = [], threading.Event()

    def run(on_row, **settings):
        given.append(settings)
        on_row(1, 3)
        go_on.wait(10)
        return _Report(None, "no such window", None)

    monkeypatch.setattr(background_desktop_tab, "run_background_batch", run)
    tab._start_batch(SETTINGS)
    assert _pump(qapp, lambda: tab._batch_progress == [1, 3])
    tab._overview.turn()
    assert "1" in tab._batch_label.text() and "3" in tab._batch_label.text()
    _open(qapp, tab, 1)                                                         # the tab goes on meanwhile
    _act(tab, "bgd_batch_btn")                                                  # one batch at a time: no dialog
    go_on.set()
    assert _pump(qapp, lambda: not tab._batch_op.busy)
    assert given == [{**SETTINGS, "mode": "hidden"}]
    assert [tab._controls.item(row).text() for row in range(tab._controls.count())] == ["1: no such window"]


def test_a_batch_is_stopped_from_the_menu(qapp, tab, world, monkeypatch):
    raised, running = [], threading.Event()

    def run(on_row, **_settings):
        on_row(2, 9)
        running.set()
        try:
            while True:
                pause(0.01)
                checkpoint()
        except ExecutionStopped as error:
            raised.append(error)
            raise

    monkeypatch.setattr(background_desktop_tab, "run_background_batch", run)
    _act(tab, "bgd_batch_stop_btn")                                             # none runs: said, nothing else
    tab._start_batch(SETTINGS)
    assert running.wait(5)
    _act(tab, "bgd_batch_stop_btn")
    assert _pump(qapp, lambda: not tab._batch_op.busy)
    assert len(raised) == 1
    assert "2" in tab._batch_label.text()
