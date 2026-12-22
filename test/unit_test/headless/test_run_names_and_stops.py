"""Names a run looks up, commands its helpers know, and work that ends when it is told to.

Found by running the documented examples: a command given ``row.email`` as a
variable name compared nothing, a placeholder with a Chinese name was typed as
it stands, a resumable or traced run did not know a program's own commands,
and a job or trigger removed or stopped during a long pass ran anyway.
"""
import subprocess
import sys
import threading
import types
from email.message import EmailMessage

import pytest

from je_auto_control.utils.exception.exceptions import AutoControlActionException, AutoControlKeyboardException
from je_auto_control.utils.executor import action_executor
from je_auto_control.utils.executor.action_executor import Executor
from je_auto_control.utils.script_vars.interpolate import interpolate_document, interpolate_value

_ROW = {"email": "a@example.org", "First name": "Ann", "count": 2, "tags": ["x", "y"]}


@pytest.fixture
def runner():
    executor = Executor()
    executor.variables.update_many({"row": _ROW, "姓名": "小明", "webhook.body": "hi"})
    return executor


# --- variables -------------------------------------------------------------------------------

@pytest.mark.parametrize("name,value", [("row.email", _ROW["email"]), ("row.tags.1", "y"), ("webhook.body", "hi")])
def test_commands_that_take_a_name_read_the_path_a_placeholder_reads(runner, name, value):
    runner.execute_action([
        ["AC_if_var", {"name": name, "op": "eq", "value": value,
                       "then": [["AC_set_var", {"name": "seen", "value": True}]]}],
        ["AC_assert_var", {"name": name, "op": "eq", "value": value}],
        ["AC_get_var", {"name": name}],
    ], raise_on_error=True)
    assert runner.variables["seen"] is True


def test_a_counter_inside_a_row_counts_on(runner):
    runner.execute_action([["AC_inc_var", {"name": "row.count", "by": 3}],
                           ["AC_set_var", {"name": "text", "value": "${row.count}"}]], raise_on_error=True)
    assert runner.variables["text"] == 5


def test_a_name_no_variable_has_is_said_in_the_log(runner, monkeypatch):
    from je_auto_control.utils.executor import flow_control
    said = []
    monkeypatch.setattr(flow_control.autocontrol_logger, "warning", lambda text, *args: said.append(text % args))
    runner.execute_action([["AC_if_var", {"name": "row.mail", "op": "eq", "value": 1, "then": []}]],
                          raise_on_error=True)
    assert said == ["AC_if_var: there is no variable 'row.mail'; it is compared as null"]


@pytest.mark.parametrize("text,expected", [
    ("${姓名}", "小明"), ("Hi ${姓名}!", "Hi 小明!"), ("${row.First name}", "Ann"),
    ("${HOME:-/root}", "${HOME:-/root}"), ("${1}", "${1}"), ("${row.count}", 2),
])
def test_a_placeholder_may_name_any_variable(text, expected):
    assert interpolate_value(text, {"row": _ROW, "姓名": "小明"}) == expected
    assert interpolate_document(text, {"row": _ROW, "姓名": "小明"}) == expected


@pytest.mark.parametrize("text", ["${姓}", "${nothing}", "${secrets.my-key}"])
def test_a_placeholder_that_names_nothing_is_an_error_and_not_text(text):
    with pytest.raises(ValueError, match="variable|secret"):
        interpolate_value(text, {})


@pytest.mark.parametrize("current,by", [("1", "1"), ("1", 1), (1, "1")])
def test_a_counter_does_not_join_text(runner, current, by):
    runner.variables.set("n", current)
    with pytest.raises(AutoControlActionException, match="numeric"):
        runner.execute_action([["AC_inc_var", {"name": "n", "by": by}]], raise_on_error=True)
    assert runner.variables["n"] == current


def test_a_state_machine_guard_sees_what_a_step_stored(runner):
    spec = {"initial": "a", "states": {
        "a": {"on_enter": [["AC_set_var", {"name": "ready", "value": True}]],
              "transitions": [{"go_to": "b", "if_var_eq": {"name": "ready", "value": True}}]},
        "b": {"final": True}}, "global_timeout_s": 5}
    record = runner.execute_action([["AC_run_state_machine", {"spec": spec}]], raise_on_error=True)
    assert next(iter(record.values()))["final_state"] == "b"


# --- a program's own commands ------------------------------------------------------------------

@pytest.fixture
def own_command(monkeypatch):
    """A command and a macro only the running executor has; the calls they got."""
    calls = []
    monkeypatch.setitem(action_executor.executor.event_dict, "AC_probe_own", lambda text="": calls.append(text))
    monkeypatch.setitem(action_executor.executor.macros, "probe",
                        {"params": [], "body": [["AC_probe_own", {"text": "macro"}]], "authority": None})
    return calls


def test_runs_with_variables_of_their_own_know_the_programs_commands(own_command, tmp_path):
    steps = [["AC_probe_own", {"text": "step"}]]
    action_executor.executor.execute_action([
        ["AC_run_resumable", {"actions": steps, "run_id": "r", "db": str(tmp_path / "c.db")}],
        ["AC_debug_trace", {"actions": steps}],
        ["AC_run_device_matrix", {"actions": steps, "devices": [{"platform": "none"}, {"platform": "none"}]}],
    ], raise_on_error=True)
    assert own_command == ["step"] * 4


def test_a_child_executor_runs_nested_lists_itself(own_command):
    from je_auto_control.utils.executor.child_executor import child_executor
    child = child_executor()
    assert "probe" in child.macros
    child.execute_action([["AC_execute_action", {"action_list": [["AC_set_var", {"name": "v", "value": 1}]]}]],
                         raise_on_error=True)
    assert child.variables["v"] == 1
    assert "v" not in action_executor.executor.variables


def test_many_equal_steps_are_each_recorded_without_counting_up():
    class Record(dict):
        looked = 0

        def __contains__(self, key):
            Record.looked += 1
            return super().__contains__(key)

    record = Record({"k": 0, **{f"k #{number}": 0 for number in range(2, 20_001)}})
    assert action_executor._unique_key(record, "k") == "k #20001"
    assert Record.looked < 40
    record = {}
    for _ in range(50):
        record[action_executor._unique_key(record, "k")] = 0
    assert list(record) == ["k"] + [f"k #{number}" for number in range(2, 51)]


# --- loops that are told to stop ----------------------------------------------------------------

@pytest.fixture
def history(monkeypatch):
    from je_auto_control.utils.scheduler import scheduler
    from je_auto_control.utils.triggers import trigger_engine
    for module in (scheduler, trigger_engine):
        monkeypatch.setattr(module, "default_history_store", types.SimpleNamespace(
            start_run=lambda *args, **kwargs: 1, finish_run=lambda *args, **kwargs: None))
        monkeypatch.setattr(module, "read_executable_action_json", lambda path: [path])


@pytest.mark.parametrize("change", ["remove", "disable", "stop"])
def test_a_job_that_is_ended_during_a_tick_does_not_run(history, change):
    from je_auto_control.utils.scheduler.scheduler import Scheduler
    ran, stop = [], threading.Event()

    def run(actions):
        ran.append(actions[0])
        {"remove": lambda: scheduler.remove_job("second"),
         "disable": lambda: scheduler.set_enabled("second", False), "stop": stop.set}[change]()

    scheduler = Scheduler(executor=run)
    for name in ("first", "second"):
        scheduler.add_job(name, 60, job_id=name).next_run_ts = 0
    scheduler._tick_once(stop)
    assert ran == ["first"]
    assert scheduler._in_flight == set()


def test_no_trigger_fires_after_the_engine_was_stopped(history):
    from je_auto_control.utils.triggers.trigger_engine import FilePathTrigger, TriggerEngine
    ran, stop = [], threading.Event()

    class Always(FilePathTrigger):
        def is_fired(self):
            return True

    engine = TriggerEngine(executor=lambda actions: (ran.append(actions[0]), stop.set()))
    for name in ("first", "second"):
        engine.add(Always(trigger_id=name, script_path=name, watch_path=name))
    engine._poll_once(stop)
    assert ran == ["first"]


class _Mailbox:
    """An IMAP server with three unread messages."""

    def __init__(self, *_args, **_kwargs):
        """The host does not matter."""

    def login(self, *_args):
        return "OK", [b""]

    def select(self, *_args, **_kwargs):
        return "OK", [b"3"]

    def response(self, _name):
        return "OK", [b"1"]

    def uid(self, command, *args):
        message = EmailMessage()
        message["Subject"] = str(args[0])
        return {"SEARCH": ("OK", [b"1 2 3"]),
                "FETCH": ("OK", [(f"{args[0]} (UID {args[0]} BODY[] ".encode(), message.as_bytes()), b")"])
                }.get(command, ("OK", [b""]))

    def logout(self):
        return "BYE", [b""]


@pytest.fixture
def mail(monkeypatch, tmp_path):
    from je_auto_control.utils.triggers import email_trigger
    monkeypatch.setattr(email_trigger.imaplib, "IMAP4_SSL", _Mailbox)
    script = tmp_path / "s.json"
    script.write_text('[["AC_screen_size"]]', encoding="utf-8")

    def watch(run):
        watcher = email_trigger.EmailTriggerWatcher(executor=run)
        return watcher, watcher.add("imap.example", "u", "p", str(script))

    return watch


def test_a_removed_mail_trigger_leaves_the_rest_of_the_mailbox_alone(mail):
    seen = []
    watcher, trigger = mail(lambda _actions, variables: (seen.append(variables["email.uid"]),
                                                         watcher.remove(trigger.trigger_id)))
    assert watcher.poll_once() == 1
    assert seen == ["1"]


def test_stopping_the_mail_watcher_waits_for_the_message_in_hand_only(mail):
    seen, reading, release = [], threading.Event(), threading.Event()

    def run(_actions, variables):
        seen.append(variables["email.uid"])
        reading.set()
        release.wait(10)

    watcher, trigger = mail(run)
    trigger.poll_seconds = 0.0
    watcher.start()
    thread = watcher._thread
    assert reading.wait(10)
    threading.Timer(0.1, release.set).start()
    watcher.stop(timeout=10)
    assert not thread.is_alive()
    assert seen == ["1"]


# --- hotkeys -------------------------------------------------------------------------------------

@pytest.mark.parametrize("given,expected", [
    ("ctrl, shift, s", ["ctrl", "shift", "s"]), ("ctrl+shift+s", ["ctrl", "shift", "s"]), ("enter", ["enter"]),
    ("ctrl, +", ["ctrl", "+"]), ("+", ["+"]), (["ctrl", "s"], ["ctrl", "s"]),
])
def test_a_hotkey_may_be_written_as_text(monkeypatch, given, expected):
    from je_auto_control.wrapper import auto_control_keyboard as keyboard
    pressed, released = [], []
    monkeypatch.setattr(keyboard, "press_keyboard_key", lambda key, *_args, **_kwargs: pressed.append(key) or str(key))
    monkeypatch.setattr(keyboard, "release_keyboard_key",
                        lambda key, *_args, **_kwargs: released.append(key) or str(key))
    keyboard.hotkey(given)
    assert pressed == expected
    assert released == expected[::-1]


@pytest.mark.parametrize("given", ["ctrl++", "ctrl, , s", "+s", ""])
def test_a_hotkey_text_with_a_missing_key_presses_nothing(monkeypatch, given):
    from je_auto_control.wrapper import auto_control_keyboard as keyboard
    monkeypatch.setattr(keyboard, "press_keyboard_key", lambda *_args, **_kwargs: pytest.fail("a key was pressed"))
    with pytest.raises(AutoControlKeyboardException, match="missing"):
        keyboard.hotkey(given)


# --- pytest helpers and the linter ------------------------------------------------------------------

def test_a_failure_picture_has_a_name_every_system_accepts(monkeypatch, tmp_path):
    import je_auto_control_pytest as plugin
    from je_auto_control.wrapper import auto_control_screen
    monkeypatch.setattr(auto_control_screen, "screenshot", lambda file_path: None)

    def name(nodeid):
        return plugin._capture_failure_screenshot(types.SimpleNamespace(nodeid=nodeid), tmp_path).name

    assert name("test/test_a.py::test_b") == "test_test_a.py__test_b.png"
    odd = name('t.py::test_c[a<b>:"|?*\\-1]')
    assert not set(odd) & set('<>:"|?*\\/')
    assert odd != name('t.py::test_c[a>b<:"|?*\\-1]')
    assert len(name("t.py::test_d[" + "x" * 400 + "]")) < 200


def test_the_linter_reads_both_forms_of_an_action_file(tmp_path, capsys):
    from je_auto_control.utils.action_lint.linter import _main
    file = tmp_path / "a.json"
    file.write_text('{"auto_control": [["AC_screen_size"]]}', encoding="utf-8")
    assert _main([str(file)]) == 0
    assert capsys.readouterr().out == ""


def test_bdd_steps_are_defined_where_they_are_registered(tmp_path):
    pytest.importorskip("pytest_bdd")
    (tmp_path / "ready.feature").write_text(
        "Feature: Ready\n  Scenario: it starts\n    Given AutoControl is ready\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text(
        "import pytest_bdd\nfrom je_auto_control.utils.pytest_plugin import bdd_steps\n"
        "bdd_steps.register_pytest_bdd_steps(pytest_bdd)\n", encoding="utf-8")
    (tmp_path / "test_ready.py").write_text(
        "from pytest_bdd import scenarios\nscenarios('ready.feature')\n", encoding="utf-8")
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path)],
                            cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert "1 passed" in result.stdout, result.stdout + result.stderr
