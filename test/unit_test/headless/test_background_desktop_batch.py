"""A batch: one action list for every row of a data list, each row on a background desktop of its own.

Stand-in desktops show the rules on every system: how many are open at once, that a failing row stops no other,
what the record keeps and which rows a second run leaves out, and what a stop does. One test on Windows runs real
programs on real desktops.
"""
import json
import sys
import threading

import pytest

from je_auto_control.utils.background_desktop import batch as batch_module
from je_auto_control.utils.background_desktop import run_background_batch, sessions
from je_auto_control.utils.background_desktop.errors import (
    BackgroundDesktopBusy, BackgroundDesktopError, BackgroundDesktopTimeout,
)
from je_auto_control.utils.exception.cancellation import CancellationToken, cancellation_scope
from je_auto_control.utils.exception.exceptions import AutoControlActionException
from je_auto_control.utils.executor.action_executor import executor
from je_auto_control.utils.executor.run_control import ExecutionStopped, StopToken, stoppable_run
from je_auto_control.utils.rbac.authorization import AuthorizationContext, authorization_scope

_COMMAND = "AC_test_batch_row"


class _Desktops:
    """Stand-ins for the desktops a batch opens: how many there were, and how many at once."""

    def __init__(self):
        self.lock, self.opened, self.open_now, self.most = threading.Lock(), 0, 0, 0
        self.full, self.close_fails = 0, False

    def __call__(self, name, mode, wake_display):
        del wake_display
        with self.lock:
            if self.full:
                self.full -= 1
                raise BackgroundDesktopBusy("every place is taken")
            self.opened += 1
            self.open_now += 1
            self.most = max(self.most, self.open_now)
            return _Desktop(self, name or f"stand-in-{self.opened}", mode)


class _Desktop:
    def __init__(self, desktops, name, mode):
        self.desktops, self.name, self.mode = desktops, name, mode

    def close(self):
        if self.desktops.close_fails:
            raise BackgroundDesktopTimeout("a program there does not answer")
        with self.desktops.lock:
            self.desktops.open_now -= 1
        return {"session": self.name}


@pytest.fixture
def desktops(monkeypatch):
    made = _Desktops()
    monkeypatch.setattr(sessions, "BackgroundDesktop", made)
    monkeypatch.setattr(sessions, "_sessions", {})
    monkeypatch.setattr(sessions, "_opening", {})
    return made


@pytest.fixture
def rows_seen(monkeypatch):
    """A command every row runs: it notes what it was given, and fails for the names in ``failing``."""
    seen = {"calls": [], "failing": set(), "lock": threading.Lock()}

    def row(name, number, session, extra=None):
        with seen["lock"]:
            seen["calls"].append((name, number, session, extra))
        if name in seen["failing"]:
            raise AutoControlActionException(f"no form for {name}")

    monkeypatch.setitem(executor.event_dict, _COMMAND, row)
    return seen


ACTIONS = [[_COMMAND, {"name": "${row.name}", "number": "${row_number}", "session": "${session}"}]]


def _rows(count):
    return [{"name": f"n{number}"} for number in range(count)]


# --- rows and desktops -------------------------------------------------------

def test_every_row_gets_its_own_data_and_desktop_and_never_more_than_asked_for_at_once(desktops, rows_seen):
    report = run_background_batch(ACTIONS, _rows(12), max_parallel=3)
    assert report.success
    assert sorted((name, number) for name, number, _session, _extra in rows_seen["calls"]) == sorted(
        (f"n{number}", number) for number in range(12))
    assert len({session for _name, _number, session, _extra in rows_seen["calls"]}) == 12
    assert (desktops.opened, desktops.open_now) == (12, 0)
    assert desktops.most <= 3
    assert sessions.list_background_desktops() == []


def test_a_failing_row_is_listed_with_its_reason_and_stops_no_other(desktops, rows_seen):
    rows_seen["failing"] = {"n1", "n3"}
    report = run_background_batch(ACTIONS, _rows(5), max_parallel=2).to_dict()
    assert (report["total"], report["passed"], report["failed"], report["success"]) == (5, 3, 2, False)
    assert [entry["row"] for entry in report["results"]] == [0, 1, 2, 3, 4]
    assert [entry["row"] for entry in report["results"] if not entry["passed"]] == [1, 3]
    assert "no form for n1" in report["results"][1]["error"]
    assert desktops.open_now == 0


def test_rows_start_from_the_callers_variables_and_keep_what_they_set(desktops, rows_seen):
    with _bound({"site": "test"}):
        run_background_batch(
            [["AC_set_var", {"name": "site", "value": "${site}-${row.name}"}],
             [_COMMAND, {"name": "${row.name}", "number": 0, "session": "", "extra": "${site}"}]], _rows(3))
        assert executor.variables.get_value("site") == "test"
    assert sorted(extra for *_rest, extra in rows_seen["calls"]) == ["test-n0", "test-n1", "test-n2"]


def _bound(variables):
    from je_auto_control.utils.script_vars.execution import execution_scope
    return execution_scope(variables)


def test_a_row_waits_for_a_place_while_others_hold_them_all(desktops, rows_seen, monkeypatch):
    monkeypatch.setattr(batch_module, "_PLACE_POLL_S", 0.01)
    desktops.full = 3
    assert run_background_batch(ACTIONS, _rows(2), max_parallel=1).success
    monkeypatch.setattr(batch_module, "PLACE_WAIT_S", 0.0)
    desktops.full = 1
    report = run_background_batch(ACTIONS, _rows(1))
    assert "every place is taken" in report.failures[0].error


def test_a_desktop_that_does_not_close_is_named_and_one_the_actions_closed_is_not(desktops, rows_seen):
    closing = [["AC_background_desktop_close", {"session": "${session}"}]]
    entry = run_background_batch(closing, _rows(1)).results[0]
    assert (entry.passed, entry.left_open) == (True, None)
    desktops.close_fails = True
    entry = run_background_batch(ACTIONS, _rows(1)).results[0]
    assert entry.passed
    assert "does not answer" in entry.left_open
    assert len(sessions._sessions) == 1


def test_what_cannot_run_is_refused_before_a_desktop_is_opened(desktops, tmp_path):
    for actions, rows, more in (
            ([["AC_no_such_command", {}]], _rows(2), {}), ([], _rows(2), {}), (ACTIONS, [], {}),
            (ACTIONS, ["text"], {}), (ACTIONS, _rows(1), {"max_parallel": 0}),
            (ACTIONS, _rows(1), {"max_parallel": sessions.MAX_SESSIONS + 1}),
            (ACTIONS, str(tmp_path / "people.txt"), {})):
        with pytest.raises((BackgroundDesktopError, AutoControlActionException)):
            run_background_batch(actions, rows, **more)
    assert desktops.opened == 0


# --- the record --------------------------------------------------------------

def test_a_second_run_does_only_what_has_not_passed(desktops, rows_seen, tmp_path):
    record = tmp_path / "batch.jsonl"
    rows_seen["failing"] = {"n7", "n42", "n99"}
    first = run_background_batch(ACTIONS, _rows(100), max_parallel=4, record_path=record)
    assert [entry.row for entry in first.failures] == [7, 42, 99]
    rows_seen["failing"] = {"n42"}
    rows_seen["calls"].clear()
    second = run_background_batch(ACTIONS, _rows(100), max_parallel=4, record_path=record, only_failed=True)
    assert sorted(name for name, *_rest in rows_seen["calls"]) == ["n42", "n7", "n99"]
    assert [entry.row for entry in second.failures] == [42]
    assert second.to_dict()["earlier"] == 97
    rows_seen["failing"] = set()
    assert run_background_batch(ACTIONS, _rows(100), record_path=record, only_failed=True).success
    assert "n42" not in record.read_text(encoding="utf-8").replace("no form for n42", "")   # no row's data


def test_a_row_that_was_running_when_the_batch_ended_is_run_again(desktops, rows_seen, tmp_path):
    record = tmp_path / "batch.jsonl"
    run_background_batch(ACTIONS, _rows(3), max_parallel=1, record_path=record)
    lines = record.read_text(encoding="utf-8").splitlines()
    cut = [line for line in lines if not (json.loads(line).get("row") == 1 and "passed" in json.loads(line))]
    record.write_text("\n".join(cut) + '\n{"row": 1, "pas', encoding="utf-8")       # and a line cut off
    rows_seen["calls"].clear()
    assert run_background_batch(ACTIONS, _rows(3), record_path=record, only_failed=True).success
    assert [name for name, *_rest in rows_seen["calls"]] == ["n1"]


def test_a_record_is_not_written_over_nor_used_for_other_data(desktops, rows_seen, tmp_path):
    record = tmp_path / "batch.jsonl"
    run_background_batch(ACTIONS, _rows(3), record_path=record)
    before = record.read_bytes()
    other = tmp_path / "notes.jsonl"
    other.write_text('{"a": 1}\n', encoding="utf-8")
    changed = [{"name": "n0"}, {"name": "someone else"}, {"name": "n2"}]
    for rows, more, reason in (
            (_rows(3), {"record_path": record}, "is there already"),
            (_rows(4), {"record_path": record, "only_failed": True}, "of a batch of 3 rows"),
            (changed, {"record_path": record, "only_failed": True}, "the data changed"),
            (_rows(3), {"record_path": other, "only_failed": True}, "is not a background batch's record"),
            (_rows(3), {"record_path": tmp_path / "none.jsonl", "only_failed": True}, "is not there"),
            (_rows(3), {"only_failed": True}, "needs the record_path"),
            (_rows(3), {"record_path": tmp_path / "none" / "batch.jsonl"}, "directory does not exist")):
        with pytest.raises(BackgroundDesktopError, match=reason):
            run_background_batch(ACTIONS, rows, **more)
    assert record.read_bytes() == before
    assert desktops.opened == 3


# --- as part of the caller's run ---------------------------------------------

@pytest.fixture
def waiting(monkeypatch):
    """A command that says it runs and then waits as long as nobody stops it."""
    started = threading.Semaphore(0)

    def wait_long():
        from je_auto_control.utils.exception.cancellation import cancellation_checkpoint
        from je_auto_control.utils.executor.run_control import pause
        started.release()
        for _turn in range(1000):
            pause(0.01)
            cancellation_checkpoint()

    monkeypatch.setitem(executor.event_dict, "AC_test_batch_wait", wait_long)
    return started


def _end_from_outside(scope, end, started, record):
    """Run a batch of ten rows, two at a time, inside ``scope`` and ``end`` it once both run; what it raised."""
    raised = []

    def run():
        with scope:
            try:
                run_background_batch([["AC_test_batch_wait", {}]], _rows(10), max_parallel=2, record_path=record)
            except BaseException as error:  # reason: the test looks at what ended the run
                raised.append(error)

    thread = threading.Thread(target=run)
    thread.start()
    assert started.acquire(timeout=10)
    assert started.acquire(timeout=10)
    end()
    thread.join(timeout=10)
    assert not thread.is_alive()
    return raised[0]


@pytest.mark.parametrize("way", ["stop", "cancel"])
def test_a_stop_ends_the_rows_that_run_and_starts_no_other(desktops, waiting, tmp_path, way):
    record = tmp_path / "batch.jsonl"
    if way == "stop":
        token = StopToken()
        error = _end_from_outside(stoppable_run(token=token), token.stop, waiting, record)
        assert isinstance(error, ExecutionStopped)
    else:
        cancel = CancellationToken(1)
        error = _end_from_outside(cancellation_scope(cancel), cancel.cancel, waiting, record)
        assert type(error).__name__ == "CancelledError"
    assert (desktops.opened, desktops.open_now) == (2, 0)
    entries = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()[1:]]
    assert len(entries) == 2
    assert all("passed" not in entry for entry in entries)              # begun; how far they came is not known


def test_rows_run_with_the_callers_rights_only(desktops, rows_seen):
    with authorization_scope(AuthorizationContext("guest", "viewer")):
        report = run_background_batch([["AC_secret_init", {"passphrase": "never set"}]], _rows(2))
    assert len(report.failures) == 2
    assert "AuthorizationError" in report.failures[0].error


# --- the command and the file ------------------------------------------------

def test_the_command_takes_a_file_and_leaves_the_rows_placeholders_to_the_rows(desktops, rows_seen, tmp_path):
    data = tmp_path / "people.csv"
    data.write_text("name\nAnn\nBob\n", encoding="utf-8")
    result = executor.execute_action(
        [["AC_background_desktop_batch", {"actions": ACTIONS, "rows": str(data), "max_parallel": 2}]],
        raise_on_error=True)
    report = next(iter(result.values()))
    assert (report["passed"], report["failed"]) == (2, 0)
    assert sorted(name for name, *_rest in rows_seen["calls"]) == ["Ann", "Bob"]


def test_the_visual_builder_may_hand_over_json_text(desktops, rows_seen):
    from je_auto_control.utils.background_desktop.commands import ac_batch
    report = ac_batch(json.dumps(ACTIONS), json.dumps(_rows(2)), "2", only_failed="false")
    assert report["success"]
    with pytest.raises(BackgroundDesktopError, match="actions is not valid JSON"):
        ac_batch("[oops", _rows(1))


# --- real programs -----------------------------------------------------------

_PROGRAM = """
import sys, time
from je_auto_control.utils.state_page.publisher import publish_state
publish_state({"name": sys.argv[1], "saved": sys.argv[1] != "Bob"}, schema="batch-test", version=1)
time.sleep(60)
"""


@pytest.mark.skipif(sys.platform != "win32", reason="a hidden desktop of Windows")
def test_real_programs_on_real_desktops_each_do_their_own_row(tmp_path, monkeypatch):
    from pathlib import Path

    import je_auto_control
    monkeypatch.setenv("PYTHONPATH", str(Path(je_auto_control.__file__).parents[1]))
    program = tmp_path / "program.py"
    program.write_text(_PROGRAM, encoding="utf-8")
    actions = [["AC_background_desktop_launch", {"session": "${session}",
                                                 "argv": [sys.executable, str(program), "${row.name}"]}],
               ["AC_background_desktop_state", {"session": "${session}", "timeout": 30,
                                                "expect": {"name": "${row.name}"}}],
               ["AC_background_desktop_state", {"session": "${session}", "timeout": 0.2, "expect": {"saved": True}}]]
    before = {entry["session"] for entry in sessions.list_background_desktops()}
    report = run_background_batch(actions, [{"name": "Ann"}, {"name": "Bob"}, {"name": "Cid"}], max_parallel=3)
    assert [entry.passed for entry in report.results] == [True, False, True], report.to_dict()
    assert {entry["session"] for entry in sessions.list_background_desktops()} == before
