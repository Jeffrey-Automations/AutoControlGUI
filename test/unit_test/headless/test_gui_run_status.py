"""The light at the end of the tab bar says what runs on any page, and Stop stops all of it."""
import os
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    widgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.fixture
def outside(monkeypatch):
    """Runs started by a hotkey, a trigger or the scheduler, and what was asked of them."""
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from je_auto_control.gui import run_status
    seen = types.SimpleNamespace(runs=[], stopped=[], forced=0)

    def stop(run_id, reason=""):
        seen.stopped.append(run_id)
        next(run for run in seen.runs if run["run_id"] == run_id)["stopping"] = True
        return True

    def force():
        seen.forced += 1
        return len(seen.runs)

    monkeypatch.setattr(run_status, "active_executions", lambda: list(seen.runs))
    monkeypatch.setattr(run_status, "stop_execution", stop)
    monkeypatch.setattr(run_status, "stop_all_script_runs", force)
    return seen


@pytest.fixture
def desk(qapp, outside):
    """Two open pages, their run monitor and the status shown for them."""
    from PySide6.QtWidgets import QWidget

    from je_auto_control.gui.run_status import RunMonitor, RunStatus

    class _Shell(QWidget):
        def __init__(self):
            super().__init__()
            self.pages = [("Record", QWidget()), ("Scheduler", QWidget())]

        def open_pages(self):
            return self.pages

    shell = _Shell()
    monitor = RunMonitor(shell)
    status = RunStatus(monitor)
    yield types.SimpleNamespace(shell=shell, monitor=monitor, status=status, outside=outside,
                                page=lambda index: shell.pages[index][1])
    for widget in (status, shell, *(page for _title, page in shell.pages)):
        widget.deleteLater()


def _publish(page, phase):
    from je_auto_control.gui._task_details import details_source_for
    from je_auto_control.gui.workspace_details import ExecutionDetails
    details_source_for(page).publish(ExecutionDetails(phase))


def test_nothing_running_leaves_the_light_off_and_stop_disabled(desk):
    assert not desk.status.light.lit
    assert not desk.status.stop.isEnabled()
    assert desk.status.label.text()


def test_a_page_that_starts_working_is_named_whichever_page_is_open(desk):
    _publish(desk.page(1), "running")
    assert desk.status.light.lit
    assert desk.status.stop.isEnabled()
    assert "Scheduler" in desk.status.light.toolTip()
    _publish(desk.page(0), "running")
    assert "2" in desk.status.light.toolTip()
    _publish(desk.page(0), "stopping")
    assert not desk.monitor.state.stopping, "one of the two still runs"
    _publish(desk.page(0), "succeeded")
    _publish(desk.page(1), "succeeded")
    assert not desk.status.light.lit


def test_a_script_no_page_started_lights_it_too(desk):
    desk.outside.runs.append({"run_id": "a", "stopping": False})
    desk.monitor.refresh()
    assert desk.monitor.state.elsewhere
    desk.status.stop.click()
    assert desk.outside.stopped == ["a"]
    assert desk.monitor.state.stopping
    assert desk.outside.forced == 0, "the first press lets the run clean up"
    desk.status.stop.click()
    assert desk.outside.forced == 1, "the second press interrupts the cleanup"


def test_stop_reaches_the_pages_and_the_scripts_running_beside_them(desk):
    asked = []
    desk.page(0).stop_running = lambda: asked.append("recorder") or True
    desk.outside.runs.append({"run_id": "scheduled", "stopping": False})
    assert desk.monitor.stop_all() == 2
    assert asked == ["recorder"]
    assert desk.outside.stopped == ["scheduled"]


def test_the_monitor_looks_for_other_runs_only_while_the_window_is_shown(desk):
    desk.monitor.set_polling(True)
    assert desk.monitor._timer.isActive()
    desk.monitor.set_polling(False)
    assert not desk.monitor._timer.isActive()


def test_a_narrow_window_keeps_the_light_and_stop(desk):
    desk.status.set_compact(True)
    assert desk.status.label.isHidden()
    assert not desk.status.light.isHidden()
    assert not desk.status.stop.isHidden()
