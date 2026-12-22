"""Managed tasks on a program that publishes its state: read it, send one named step, read it again.

A stand-in program changes its state when it is told to, so every way a step can go wrong is checked: the
state moved on before it was sent, the step was not called for, the program never got there, another process
answered. The live test, on Windows, runs four tasks side by side, one of whose programs hangs.
"""
from io import BytesIO
import subprocess  # nosec B404  # reason: asks the system which processes run, with a literal argv
import sys
import time
from types import SimpleNamespace

import pytest

from je_auto_control.utils.agent_runtime import AgentRuntime, AgentTaskSpec
from je_auto_control.utils.agent_runtime import background_desktop_native_target as native
from je_auto_control.utils.agent_runtime.background_desktop_steps import STEP_TOOL, bind_step, state_settings
from je_auto_control.utils.agent_runtime.background_desktop_worker import BackgroundDesktopWorker
from je_auto_control.utils.agent_runtime.background_state_target import BackgroundStateTarget
from je_auto_control.utils.agent_runtime.errors import AgentEffectUnknown, AgentObservationStale, AgentTaskError
from je_auto_control.utils.agent_runtime.model_tools import offered_tools
from je_auto_control.utils.agent_runtime.models import AgentTaskBudget
from je_auto_control.utils.agent_runtime.semantic_target import SemanticSnapshot
from je_auto_control.utils.agent_runtime.target_config import AgentTargetProfile
from je_auto_control.utils.agent_runtime.target_dispatch import fingerprint
from je_auto_control.utils.agent_runtime.target_factory import build_target
from je_auto_control.utils.background_desktop._states import holds
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.state_page.page import PageState

_PROGRAM = "C:\\tools\\editor.exe" if sys.platform == "win32" else "/opt/editor"
_STATE = {"schema": "my-editor", "version": 1, "fields": ["screen", "saved", "text"]}
_WRITE = {"when": {"screen": "editor"}, "inputs": ["line"],
          "do": [{"tool": "AC_background_desktop_type", "arguments": {"text": {"input": "line"}}}],
          "until": {"text": {"input": "line"}}}
_SAVE = {"when": {"screen": "editor", "saved": False},
         "do": [{"tool": "AC_background_desktop_key", "arguments": {"key": "ctrl+s"}}],
         "until": {"saved": True}, "timeout": 5}
_STEPS = {"write": _WRITE, "save": _SAVE}


def _profile(tools=(STEP_TOOL,), **settings):
    given = {"program": [_PROGRAM], "window": "Editor", "state": _STATE, "steps": _STEPS, **settings}
    return AgentTargetProfile(name="editor", kind="background_desktop", allowed_tools=tuple(tools),
                              settings={name: value for name, value in given.items() if value is not None})


def _spec(profile=None, criteria=None, **options):
    pinned = profile or _profile()
    return AgentTaskSpec(goal="write a line", target="editor", allowed_tools=(STEP_TOOL,),
                         success_criteria=tuple(criteria or ({"kind": "actions_complete"},)),
                         budget=AgentTaskBudget(action_seconds=20.0),
                         options={"target_profile": {"name": pinned.name, "digest": pinned.digest}, **options})


class _Editor:
    """A stand-in desktop whose one program publishes ``screen``, ``saved`` and ``text``."""

    def __init__(self):
        self.name, self.closed, self.sent = "ac-stand-in", 0, []
        self.fields = {"screen": "editor", "saved": False, "text": "", "secret": "not for the task"}
        self.schema, self.version, self.revision, self.program = "my-editor", 1, 1, 41
        self.published, self.answering, self.works, self.disturbed = True, True, True, False
        self.after_send = lambda: None

    def publish(self, **fields):
        self.fields = {**self.fields, **fields}
        self.revision += 1

    def state(self, expect=None, timeout=10.0, poll=0.1, program=None):
        if not self.published or (expect and not holds(self.fields, expect)):
            raise BackgroundDesktopTimeout(f"the program's state did not become {expect}")
        return PageState(schema=self.schema, version=self.version, revision=self.revision, program=self.program,
                         fields=dict(self.fields))

    def launch(self, argv, working_directory=None, chromium=False, electron=False, unmodified=False):
        return {"pid": 41}

    def wait_window(self, window=None, gone=False, control_text=None, timeout=10.0, _poll=0.1):
        return {"window": 7}

    def program_windows(self):
        return [{"window": 7, "title": "Editor", "pid": 41, "class_name": "W", "rect": [50, 60, 200, 100]}]

    windows = program_windows

    def answers(self, _window):
        return self.answering

    def _send(self, *call, **fields):
        self.sent.append(call)
        if self.works:
            self.publish(**fields)
        self.after_send()

    def type_text(self, _window, text):
        self._send("type", text, text=text, saved=False)
        return {"characters": len(text)}

    def press_key(self, _window, key):
        self._send("key", key, saved=True)
        return {"key": key}

    def watch_noninterference(self):
        editor = self

        class Watch:
            evidence = SimpleNamespace(disturbed=False, detail="")

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.evidence = SimpleNamespace(disturbed=editor.disturbed, detail="its window came to the front")
        return Watch()

    def close(self):
        self.closed += 1


@pytest.fixture
def editor():
    return _Editor()


def _opened(editor, **settings):
    profile = _profile(**settings)
    target = BackgroundStateTarget(open_desktop=lambda: editor)
    target.bind(profile.to_dict()["settings"])
    assert target.ready(_spec(profile)) == (True, "")
    return target


def _step(target, name, seen=None, **inputs):
    seen = seen or SemanticSnapshot.from_dict(target.observe())
    return target.perform_grounded(STEP_TOOL, {"step": name, "inputs": inputs}, expected=seen, operation_id="op-1")


# --- what a profile may say -----------------------------------------------------

def test_a_profile_fills_in_what_its_steps_leave_out():
    settings = _profile().to_dict()["settings"]
    assert settings["state"]["fields"] == ["saved", "screen", "text"]
    assert settings["steps"]["save"]["inputs"] == [] and settings["steps"]["write"]["timeout"] == 10.0


@pytest.mark.parametrize("settings", [
    {"steps": None}, {"state": None}, {"steps": {}}, {"steps": {"a b": _SAVE}},
    {"state": {"schema": "my-editor", "version": 1}}, {"state": {**_STATE, "fields": []}},
    {"state": {**_STATE, "fields": ["saved", "saved"]}}, {"state": {**_STATE, "schema": "my editor"}},
    {"state": {**_STATE, "version": True}}, {"steps": {"save": {"do": _SAVE["do"]}}},
    {"steps": {"save": {**_SAVE, "until": {}}}}, {"steps": {"save": {**_SAVE, "until": {"secret": 1}}}},
    {"steps": {"save": {**_SAVE, "when": {"secret": 1}}}}, {"steps": {"save": {**_SAVE, "timeout": 0}}},
    {"steps": {"save": {**_SAVE, "timeout": float("inf")}}}, {"steps": {"save": {**_SAVE, "do": []}}},
    {"steps": {"save": {**_SAVE, "do": [{"tool": "AC_background_desktop_launch", "arguments": {"argv": ["x"]}}]}}},
    {"steps": {"save": {**_SAVE, "do": [{"tool": "AC_background_desktop_key", "arguments": {}}]}}},
    {"steps": {"save": {**_SAVE, "do": [{"tool": "AC_background_desktop_key",
                                         "arguments": {"key": "a", "session": "s"}}]}}},
    {"steps": {"save": {**_SAVE, "inputs": ["unused"]}}}, {"steps": {"write": {**_WRITE, "inputs": []}}},
], ids=str)
def test_a_state_or_step_that_could_mean_something_else_is_refused(settings):
    with pytest.raises(AgentTaskError):
        _profile(**settings)


def test_a_profile_grants_window_tools_or_steps_and_never_both():
    with pytest.raises(AgentTaskError, match="and nothing else"):
        _profile(tools=(STEP_TOOL, "AC_background_desktop_type"))
    with pytest.raises(AgentTaskError, match="and nothing else"):
        _profile(tools=("AC_background_desktop_type",))
    with pytest.raises(AgentTaskError, match="requires a profile with a state"):
        _profile(state=None, steps=None)
    assert _profile(tools=("AC_background_desktop_type",), state=None, steps=None)


# --- opening and looking ----------------------------------------------------------

def test_a_program_that_never_says_how_it_is_leaves_no_desktop(editor):
    editor.published = False
    with pytest.raises(AgentTaskError, match="did not publish its state while it was starting"):
        _opened(editor)
    assert editor.closed == 1


def test_an_observation_is_the_state_the_profile_names_and_nothing_else(editor):
    target = _opened(editor)
    seen = target.observe()
    assert seen["fields"] == {"saved": False, "screen": "editor", "text": ""}
    assert (seen["source"], seen["consistency"], seen["schema_version"]) == (
        "state_page", "sequence_checked", "my-editor:1")
    assert "not for the task" not in str(seen)
    assert SemanticSnapshot.from_dict(seen).same_state(SemanticSnapshot.from_dict(target.observe()))
    editor.publish(saved=True)
    assert not SemanticSnapshot.from_dict(seen).same_state(SemanticSnapshot.from_dict(target.observe()))


@pytest.mark.parametrize("change, said", [({"schema": "other"}, "another state"), ({"version": 2}, "another state"),
                                          ({"fields": {"screen": "editor"}}, "no field saved, text")])
def test_a_program_that_says_something_else_than_the_profile_is_not_driven(editor, change, said):
    target = _opened(editor)
    vars(editor).update(change)
    with pytest.raises(AgentTaskError, match=said):
        target.observe()


def test_a_stuck_program_is_named_before_its_old_state_is_believed(editor, monkeypatch):
    from je_auto_control.utils.agent_runtime import background_desktop_target
    target = _opened(editor)
    monkeypatch.setattr(background_desktop_target, "ANSWER_S", 0.2)
    editor.answering = False
    with pytest.raises(AgentTaskError, match="does not answer"):
        target.observe()


# --- one step -----------------------------------------------------------------------

def test_a_step_is_sent_once_and_read_back(editor):
    target = _opened(editor)
    receipt = _step(target, "write", line="hello")
    assert editor.sent == [("type", "hello")]
    assert receipt.comparison == "non_atomic"
    assert receipt.to_dict()["result"]["fields"]["text"] == "hello"
    assert _step(target, "save").to_dict()["result"]["fields"]["saved"] is True
    with pytest.raises(AgentTaskError, match="require grounded dispatch"):
        target.perform(STEP_TOOL, {"step": "save"})


def test_nothing_is_sent_once_the_state_has_moved_on(editor):
    target = _opened(editor)
    seen = SemanticSnapshot.from_dict(target.observe())
    editor.publish(screen="menu")
    editor.publish(screen="editor")                        # the same words, said again: not the same moment
    with pytest.raises(AgentObservationStale):
        _step(target, "write", seen, line="hello")
    assert editor.sent == []


@pytest.mark.parametrize("fields, said", [({"screen": "menu"}, "needs"), ({"text": "hello"}, "is not needed")])
def test_a_step_the_state_does_not_call_for_is_not_sent(editor, fields, said):
    target = _opened(editor)
    editor.publish(**fields)
    with pytest.raises(AgentTaskError, match=said):
        _step(target, "write", line="hello")
    assert editor.sent == []


def _other_process(editor):
    editor.program = 77


def _refuses(_editor):
    raise BackgroundDesktopError("window 7 is gone")


@pytest.mark.parametrize("trouble, said", [
    (lambda editor: None, "its result was not seen"), (_refuses, "stopped at input 1 of 1"),
    (lambda editor: (editor.publish(text="hello"), _other_process(editor)), "another process answered"),
    (lambda editor: (editor.publish(text="hello"), vars(editor).update(schema="other")), "another state"),
    (lambda editor: (editor.publish(text="hello"), vars(editor).update(disturbed=True)), "was disturbed"),
])
def test_a_step_that_was_sent_and_not_answered_is_an_unknown_effect(editor, trouble, said):
    target = _opened(editor)
    editor.works, editor.after_send = False, lambda: trouble(editor)
    with pytest.raises(AgentEffectUnknown, match=said):
        _step(target, "write", line="hello")
    assert len(editor.sent) == 1


@pytest.mark.parametrize("arguments", [
    {}, {"step": "quit"}, {"step": "write"}, {"step": "write", "inputs": {"line": 1}},
    {"step": "write", "inputs": {"line": "a", "more": "b"}}, {"step": "write", "inputs": {"line": "a" * 8001}},
    {"step": "save", "window": 7}, {"step": "save", "inputs": {"line": "a"}}, {"step": ["save"]},
], ids=lambda value: str(value)[:60])
def test_a_task_gives_a_steps_name_and_its_inputs_and_nothing_else(arguments):
    steps = state_settings({"state": _STATE, "steps": _STEPS})["steps"]
    with pytest.raises(AgentTaskError):
        bind_step(steps, arguments)


def test_an_input_that_looks_like_a_placeholder_stays_text():
    steps = state_settings({"state": _STATE, "steps": _STEPS})["steps"]
    step = bind_step(steps, {"step": "write", "inputs": {"line": '{"input": "line"}'}})
    assert step.actions == (("AC_background_desktop_type", {"text": '{"input": "line"}'}),)


# --- the helper, the host and the model --------------------------------------------------

def test_the_helper_runs_grounded_steps_and_says_that_it_can(editor, monkeypatch):
    from je_auto_control.utils.agent_runtime import background_desktop_worker, target_config
    for module in (background_desktop_worker, target_config):       # the stand-in desktop needs no Windows
        monkeypatch.setattr(module, "check_host_platform", lambda _profile: None)
    worker = BackgroundDesktopWorker(BytesIO(), BytesIO(), target=BackgroundStateTarget(open_desktop=lambda: editor))
    profile = _profile()
    try:
        ready = worker._dispatch("bootstrap", {})
        assert (ready["background_desktop"], ready["semantic"]) == (1, 1)
        worker._dispatch("configure", {"spec": _spec(profile).to_dict(), "owner": {}, "profile": profile.to_dict()})
        seen = worker._dispatch("observe", {})
        reply = worker._dispatch("perform_grounded", {
            "tool": STEP_TOOL, "arguments": {"step": "write", "inputs": {"line": "hello"}}, "expected": seen,
            "operation_id": "op-1"})
        assert reply["operation_id"] == "op-1" and editor.sent == [("type", "hello")]
    finally:
        worker.close()
    assert editor.closed == 1


def test_the_host_holds_the_state_target_to_its_state_and_to_no_input(monkeypatch, tmp_path, editor):
    monkeypatch.setattr(native.Path, "home", lambda: tmp_path)
    host = build_target(_profile())
    assert isinstance(host, native.NativeBackgroundStateTarget) and host._argv[-1] == "--state"
    assert "background-desktop-" in str(host._resource_path)
    assert host.supports_readonly_completion is False and host._requires_presence(_spec()) is False
    assert not isinstance(host, native.NativeBackgroundDesktopTarget)
    with pytest.raises(AgentTaskError, match="cannot send desktop input"):
        host._input({"kind": "key_press", "key": "a"})
    seen = _opened(editor).observe()
    assert fingerprint(host, seen) == fingerprint(host, {**seen, "observation_id": "another"})
    changed = {**seen, "fields": {**seen["fields"], "saved": True}, "revision": seen["revision"] + 2}
    assert fingerprint(host, seen) != fingerprint(host, changed)


def test_a_model_is_offered_the_profiles_steps_by_name(monkeypatch, tmp_path):
    monkeypatch.setattr(native.Path, "home", lambda: tmp_path)
    [tool] = offered_tools([STEP_TOOL], build_target(_profile()).steps)
    function = tool["function"]
    assert function["name"] == STEP_TOOL
    assert function["parameters"]["properties"]["step"]["enum"] == ["save", "write"]
    assert "takes inputs line" in function["description"] and "ctrl+s" not in function["description"]


# --- the runtime over the stand-in ----------------------------------------------------------

_SAVED = {"kind": "semantic", "tool": STEP_TOOL, "fields": {"saved": True, "text": "hello"}}


@pytest.fixture
def running(editor, tmp_path):
    """A task on the stand-in editor, through the runtime and its records but without a helper process."""
    profile = _profile()
    target = BackgroundStateTarget(open_desktop=lambda: editor)
    target.bind(profile.to_dict()["settings"])
    runtime = AgentRuntime(tmp_path / "runtime.sqlite", targets={"editor": target})
    task = runtime.submit(AgentTaskSpec(goal="write a line", target="editor", mode="external",
                                        allowed_tools=(STEP_TOOL,), success_criteria=(_SAVED,))).task_id
    yield runtime, task
    runtime.close()


def _act(runtime, task, step, seen=None, **inputs):
    seen = seen or runtime.observe(task)
    return runtime.act(task, {"tool": STEP_TOOL, "observation_id": seen.observation_id,
                              "arguments": {"step": step, "inputs": inputs}})


def test_a_task_is_complete_when_the_program_says_so_after_its_step(running, editor):
    runtime, task = running
    _act(runtime, task, "write", line="hello")
    _act(runtime, task, "save")
    assert runtime.finish(task).state == "succeeded"
    assert editor.sent == [("type", "hello"), ("key", "ctrl+s")]


def test_a_state_from_before_the_step_proves_nothing(running, editor):
    runtime, task = running
    editor.publish(saved=True, text="hello")               # already so, and not this task's doing
    runtime.observe(task)
    assert runtime.finish(task).state != "succeeded"


def test_a_refused_step_is_no_attempt_and_the_task_can_go_on(running, editor):
    runtime, task = running
    editor.publish(screen="menu")
    with pytest.raises(AgentTaskError, match="needs"):
        _act(runtime, task, "save")
    assert runtime.store.actions(task) == [] and editor.sent == []
    editor.publish(screen="editor")
    _act(runtime, task, "write", line="hello")
    _act(runtime, task, "save")
    assert runtime.finish(task).state == "succeeded"


def test_a_step_without_an_answer_is_not_sent_again(running, editor):
    runtime, task = running
    editor.works = False
    with pytest.raises(AgentEffectUnknown):
        _act(runtime, task, "write", line="hello")
    assert runtime.store.actions(task)[-1]["status"] == "uncertain"
    assert runtime.get(task).state == "waiting_user"
    with pytest.raises(AgentTaskError):
        _act(runtime, task, "write", line="hello")
    assert editor.sent == [("type", "hello")]


# --- the whole chain, on real hidden desktops ------------------------------------------------

_LIVE_EDITOR = '''
import pathlib, sys, time, tkinter as tk
from je_auto_control.utils.state_page.publisher import StatePublisher
title, saved, hangs = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3] == "hangs"
page = StatePublisher("my-editor", 1)
root = tk.Tk(); root.title(title); root.geometry("320x160+40+40")
text = tk.StringVar(root); entry = tk.Entry(root, width=30, textvariable=text); entry.pack(); entry.focus_set()
def say(done): page.publish({"screen": "editor", "saved": done, "text": text.get()})
def save(_event=None):
    while hangs: time.sleep(1)
    saved.write_text(text.get(), encoding="utf-8"); say(True)
text.trace_add("write", lambda *_: say(False)); say(False)
root.bind("<Control-s>", save); root.after(90000, root.destroy); root.mainloop()
'''


def _live_task(runtime, folder, name, hangs):
    title = f"ac-state-{folder.name}-{name}"
    runtime.target_profiles.control("register", {
        "name": name, "kind": "background_desktop", "allowed_tools": [STEP_TOOL],
        "settings": {"program": [sys.executable, str(folder / "editor.py"), title, str(folder / f"{name}.txt"),
                                 "hangs" if hangs else "works"],
                     "window": title, "start_seconds": 60, "state": _STATE, "steps": _STEPS}})
    return runtime.submit({
        "goal": "save a line", "target": name, "mode": "external", "allowed_tools": [STEP_TOOL],
        "budget": {"action_seconds": 60, "wall_seconds": 300},
        "success_criteria": [{"kind": "semantic", "tool": STEP_TOOL,
                              "fields": {"saved": True, "text": f"line of {name}"}}]}).task_id


@pytest.mark.skipif(sys.platform != "win32", reason="opens real hidden desktops")
def test_tasks_side_by_side_are_complete_when_their_own_programs_say_so(tmp_path):
    if subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                      capture_output=True, check=False).returncode:
        pytest.skip("this Python has no working Tk")
    folder = tmp_path.resolve()
    (folder / "editor.py").write_text(_LIVE_EDITOR, encoding="utf-8")
    runtime = AgentRuntime(folder / "runtime.sqlite")
    names = ("first", "hung", "second", "third")
    try:
        tasks = {name: _live_task(runtime, folder, name, hangs=name == "hung") for name in names}
        for name, task in tasks.items():                       # all four programs are open from here on
            _act(runtime, task, "write", line=f"line of {name}")
        with pytest.raises(AgentEffectUnknown, match="its result was not seen"):
            _act(runtime, tasks["hung"], "save")
        for name in ("first", "second", "third"):
            _act(runtime, tasks[name], "save")
            assert runtime.finish(tasks[name]).state == "succeeded"
            assert (folder / f"{name}.txt").read_text(encoding="utf-8") == f"line of {name}"
        assert runtime.get(tasks["hung"]).state == "waiting_user"
        assert not (folder / "hung.txt").exists()
    finally:
        started = time.monotonic()
        runtime.close()
    assert time.monotonic() - started < 40
