"""Managed tasks on a program that reads a control page: a step writes one command, and its state answers.

A stand-in program takes what its profile's ``control`` allows, so every way a written step can go wrong is
checked. The live test, on Windows, runs a real program on a hidden desktop that has no keyboard handling at all.
"""
import subprocess  # nosec B404  # reason: asks whether this Python has Tk, with a literal argv
import sys
from types import SimpleNamespace

import pytest

from je_auto_control.utils.agent_runtime import AgentRuntime, AgentTaskSpec
from je_auto_control.utils.agent_runtime import background_desktop_native_target as native
from je_auto_control.utils.agent_runtime.background_desktop_steps import STEP_TOOL, bind_step
from je_auto_control.utils.agent_runtime.background_state_target import BackgroundStateTarget
from je_auto_control.utils.agent_runtime.errors import AgentEffectUnknown, AgentObservationStale, AgentTaskError
from je_auto_control.utils.agent_runtime.model_tools import offered_tools
from je_auto_control.utils.agent_runtime.target_config import AgentTargetProfile
from je_auto_control.utils.agent_runtime.target_factory import build_target
from je_auto_control.utils.background_desktop._states import holds
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.process_memory.models import FailureReason
from je_auto_control.utils.state_page import ControlPageError, PageState

_PROGRAM = "C:\\tools\\player.exe" if sys.platform == "win32" else "/opt/player"
_STATE = {"schema": "player", "version": 1, "fields": ["screen", "speed", "paused", "title"]}
_CONTROL = {"schema": "player-control", "version": 2, "fields": {
    "speed": {"type": "int", "min": 0, "max": 10}, "paused": {"type": "bool"},
    "title": {"type": "text", "max_length": 20}, "track": {"type": "text", "choices": ["one", "two"]}}}
_SPEED = {"when": {"screen": "play"}, "inputs": ["speed"], "write": {"speed": {"input": "speed"}, "paused": False},
          "until": {"speed": {"input": "speed"}, "paused": False}}
_PAUSE = {"write": {"paused": True}, "until": {"paused": True}, "timeout": 5}
_NAME = {"inputs": ["title"], "write": {"title": {"input": "title"}}, "until": {"title": {"input": "title"}}}
_KEY = {"do": [{"tool": "AC_background_desktop_key", "arguments": {"key": "space"}}], "until": {"paused": True}}
_STEPS = {"speed": _SPEED, "pause": _PAUSE, "name": _NAME, "key": _KEY}


def _profile(**settings):
    given = {"program": [_PROGRAM], "window": "Player", "state": _STATE, "control": _CONTROL, "steps": _STEPS,
             **settings}
    return AgentTargetProfile(name="player", kind="background_desktop", allowed_tools=(STEP_TOOL,),
                              settings={name: value for name, value in given.items() if value is not None})


class _Player:
    """A stand-in desktop whose one program obeys its control page."""

    def __init__(self):
        self.name, self.closed, self.told, self.keys = "ac-stand-in", 0, [], []
        self.fields = {"screen": "play", "speed": 1, "paused": True, "title": ""}
        self.revision, self.obeys, self.refusal = 1, True, None

    def publish(self, **fields):
        self.fields = {**self.fields, **fields}
        self.revision += 1

    def state(self, expect=None, timeout=10.0, poll=0.1, program=None):
        if expect and not holds(self.fields, expect):
            raise BackgroundDesktopTimeout(f"the program's state did not become {expect}")
        return PageState(schema="player", version=1, revision=self.revision, program=77, fields=dict(self.fields))

    def control(self, fields, program=None, schema="control", version=1):
        if self.refusal is not None:
            raise self.refusal
        self.told.append((dict(fields), program, schema, version))
        if self.obeys:
            self.publish(**fields)
        return {"program": program, "schema": schema, "version": version, "revision": len(self.told),
                "fields": dict(fields)}

    def launch(self, argv, working_directory=None, chromium=False, electron=False, unmodified=False):
        return {"pid": 41}                              # a launcher: the program that publishes is process 77

    def wait_window(self, window=None, gone=False, control_text=None, timeout=10.0, _poll=0.1):
        return {"window": 7}

    def program_windows(self):
        return [{"window": 7, "title": "Player", "pid": 77, "class_name": "W", "rect": [0, 0, 200, 100]}]

    windows = program_windows

    def answers(self, _window):
        return True

    def press_key(self, _window, key):
        self.keys.append(key)
        self.publish(paused=True)
        return {"key": key}

    def watch_noninterference(self):
        class Watch:
            evidence = SimpleNamespace(disturbed=False, detail="")

            def __enter__(self):
                return self

            def __exit__(self, *_):
                """Nothing is disturbed here."""
        return Watch()

    def close(self):
        self.closed += 1


@pytest.fixture
def player():
    return _Player()


@pytest.fixture
def running(player, tmp_path):
    """A task on the stand-in player, through the runtime and its records but without a helper process."""
    target = BackgroundStateTarget(open_desktop=lambda: player)
    target.bind(_profile().to_dict()["settings"])
    runtime = AgentRuntime(tmp_path / "runtime.sqlite", targets={"player": target})
    task = runtime.submit(AgentTaskSpec(
        goal="play fast", target="player", mode="external", allowed_tools=(STEP_TOOL,),
        success_criteria=({"kind": "semantic", "tool": STEP_TOOL, "fields": {"speed": 7, "paused": False}},))).task_id
    yield runtime, task
    runtime.close()


def _act(runtime, task, step, seen=None, **inputs):
    seen = seen or runtime.observe(task)
    return runtime.act(task, {"tool": STEP_TOOL, "observation_id": seen.observation_id,
                              "arguments": {"step": step, "inputs": inputs}})


# --- what a profile may say -----------------------------------------------------

def test_a_profile_with_a_control_is_checked_again_to_the_same_settings():
    settings = _profile().to_dict()["settings"]
    assert settings["control"]["fields"]["speed"] == {"type": "int", "min": 0, "max": 10}
    assert "do" not in settings["steps"]["speed"] and "write" not in settings["steps"]["key"]
    again = AgentTargetProfile.from_dict(_profile().to_dict())
    assert again.to_dict()["settings"] == settings and again.digest == _profile().digest


def test_a_profile_without_a_control_keeps_its_settings():
    settings = _profile(control=None, steps={"key": _KEY}).to_dict()["settings"]
    assert "control" not in settings and set(settings["steps"]["key"]) == {"inputs", "when", "do", "until", "timeout"}


@pytest.mark.parametrize("settings, said", [
    ({"control": None}, "has no control"), ({"state": None}, "given together"),
    ({"state": None, "steps": None}, "only with them"), ({"control": {"schema": "a", "version": 1}}, "holds schema"),
    ({"control": {**_CONTROL, "schema": "a b"}}, "schema"), ({"control": {**_CONTROL, "fields": {}}}, "1 to 64"),
    ({"control": {**_CONTROL, "fields": {"speed": {"type": "float"}}}}, "needs a type"),
    ({"control": {**_CONTROL, "fields": ["speed"]}}, "1 to 64"),
    ({"steps": {"both": {**_KEY, "write": {"paused": True}}}}, "one of do or write"),
    ({"steps": {"none": {"until": {"paused": True}}}}, "one of do or write"),
    ({"steps": {"s": {**_PAUSE, "write": {}}}}, "one or more fields"),
    ({"steps": {"s": {**_PAUSE, "write": ["paused"]}}}, "one or more fields"),
    ({"steps": {"s": {**_PAUSE, "write": {"paused": 1}}}}, "not true or false"),
    ({"steps": {"s": {**_PAUSE, "write": {"speed": 11}}}}, "outside 0..10"),
    ({"steps": {"s": {**_PAUSE, "write": {"speed": None}}}}, "not a whole number"),
    ({"steps": {"s": {**_PAUSE, "write": {"volume": 1}}}}, "not a writable field"),
    ({"steps": {"s": {**_NAME, "write": {"volume": {"input": "title"}}}}}, "does not allow"),
    ({"steps": {"s": {**_NAME, "write": {"title": {"input": "title"}, "speed": {"input": "title"}}}}},
     "different types"),
    ({"steps": {"s": {**_PAUSE, "inputs": ["unused"]}}}, "must use the inputs"),
], ids=str)
def test_a_control_or_a_step_that_could_not_be_held_to_is_refused(settings, said):
    with pytest.raises(AgentTaskError, match=said):
        _profile(**settings)


# --- what a task may give ---------------------------------------------------------

def _bound(step, **inputs):
    settings = _profile().to_dict()["settings"]
    return bind_step(settings["steps"], {"step": step, "inputs": inputs}, settings["control"])


def test_an_input_takes_the_type_of_the_field_it_fills():
    step = _bound("speed", speed=7)
    assert (step.write, step.until, step.actions) == ({"speed": 7, "paused": False}, {"speed": 7, "paused": False}, ())
    assert _bound("name", title="7").write == {"title": "7"}


@pytest.mark.parametrize("step, inputs, said", [
    ("speed", {"speed": "7"}, "is a whole number"), ("speed", {"speed": True}, "is a whole number"),
    ("speed", {"speed": 11}, "outside 0..10"), ("speed", {}, "takes the inputs"),
    ("name", {"title": 7}, "is text"), ("name", {"title": "x" * 21}, "longer than 20"),
    ("name", {"title": "a\x00"}, "is text"), ("pause", {"paused": True}, "takes the inputs"),
], ids=str)
def test_what_the_program_would_drop_is_refused_before_it_is_written(step, inputs, said):
    with pytest.raises(AgentTaskError, match=said):
        _bound(step, **inputs)


def test_a_model_is_told_what_each_input_takes(monkeypatch, tmp_path):
    monkeypatch.setattr(native.Path, "home", lambda: tmp_path)
    target = build_target(_profile())
    [tool] = offered_tools([STEP_TOOL], target.steps, target.control)
    function = tool["function"]
    assert 'takes inputs speed {"max": 10, "min": 0, "type": "int"}, leads to' in function["description"]
    assert 'title {"max_length": 20, "type": "text"}' in function["description"]
    assert function["parameters"]["properties"]["inputs"]["additionalProperties"] == {"type": ["string", "integer"]}


# --- one written step ---------------------------------------------------------------

def test_a_task_is_complete_when_the_program_says_it_obeyed(running, player):
    runtime, task = running
    _act(runtime, task, "speed", speed=7)
    assert player.told == [({"speed": 7, "paused": False}, 41, "player-control", 2)]
    assert runtime.finish(task).state == "succeeded"
    [action] = runtime.store.actions(task)
    assert "'command': 1" in str(action) or '"command": 1' in str(action) or '"command":1' in str(action)


def test_written_steps_and_sent_steps_go_together(running, player):
    runtime, task = running
    _act(runtime, task, "speed", speed=7)
    _act(runtime, task, "key")
    _act(runtime, task, "speed", speed=7)
    assert player.keys == ["space"] and len(player.told) == 2
    assert runtime.finish(task).state == "succeeded"


def test_a_command_outside_the_control_is_no_attempt(running, player):
    runtime, task = running
    with pytest.raises(AgentTaskError, match="outside 0..10"):
        _act(runtime, task, "speed", speed=11)
    player.publish(screen="menu")
    with pytest.raises(AgentTaskError, match="needs"):
        _act(runtime, task, "speed", speed=7)
    assert player.told == [] and runtime.store.actions(task) == []


def test_nothing_is_written_once_the_state_has_moved_on(running, player):
    runtime, task = running
    seen = runtime.observe(task)
    player.publish(title="another")
    with pytest.raises(AgentObservationStale):
        _act(runtime, task, "speed", seen, speed=7)
    assert player.told == []


def test_a_command_the_program_ignores_is_an_unknown_effect_and_not_written_again(running, player):
    runtime, task = running
    player.obeys = False
    with pytest.raises(AgentEffectUnknown, match="its result was not seen"):
        _act(runtime, task, "speed", speed=7)
    assert runtime.store.actions(task)[-1]["status"] == "uncertain"
    with pytest.raises(AgentTaskError):
        _act(runtime, task, "speed", speed=7)
    assert len(player.told) == 1


@pytest.mark.parametrize("refusal", [
    BackgroundDesktopError("no program 41 was launched on this background desktop"),
    ControlPageError(FailureReason.UNSUPPORTED, "the command is 70000 bytes; the page holds 65408")], ids=repr)
def test_a_command_that_was_not_written_says_so(running, player, refusal):
    runtime, task = running
    player.refusal = refusal
    with pytest.raises(AgentTaskError, match="was not written") as caught:
        _act(runtime, task, "speed", speed=7)
    assert not isinstance(caught.value, AgentEffectUnknown) and str(refusal) in str(caught.value)


# --- the whole chain, on a real hidden desktop ------------------------------------------

_LIVE_PLAYER = '''
import sys, tkinter as tk
from je_auto_control.utils.state_page.publisher import StatePublisher
from je_auto_control.utils.state_page.subscriber import ControlSpec, ControlSubscriber
control = ControlSubscriber(ControlSpec({"speed": {"type": "int", "min": 0, "max": 10}, "paused": {"type": "bool"}}))
page = StatePublisher("player", 1)
root = tk.Tk(); root.title(sys.argv[1]); root.geometry("200x100+40+40")
state, applied = {"screen": "play", "speed": 1, "paused": True, "title": ""}, 0
def look():
    global applied
    command = control.read()
    if command is not None and command.revision != applied and command.schema == "player-control":
        applied = command.revision
        state.update(command.fields)
    page.publish(state)
    root.after(20, look)
look(); root.after(90000, root.destroy); root.mainloop()
'''


@pytest.mark.skipif(sys.platform != "win32", reason="opens a real hidden desktop")
def test_a_real_program_without_any_keyboard_handling_does_what_its_task_writes(tmp_path):
    if subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                      capture_output=True, check=False).returncode:
        pytest.skip("this Python has no working Tk")
    folder = tmp_path.resolve()
    (folder / "player.py").write_text(_LIVE_PLAYER, encoding="utf-8")
    title = f"ac-control-{folder.name}"
    profile = _profile(program=[sys.executable, str(folder / "player.py"), title], window=title, start_seconds=60)
    runtime = AgentRuntime(folder / "runtime.sqlite")
    try:
        runtime.target_profiles.control("register", profile.to_dict())
        task = runtime.submit({
            "goal": "play fast", "target": "player", "mode": "external", "allowed_tools": [STEP_TOOL],
            "budget": {"action_seconds": 60, "wall_seconds": 300},
            "success_criteria": [{"kind": "semantic", "tool": STEP_TOOL, "fields": {"speed": 7, "paused": False}}],
        }).task_id
        with pytest.raises(AgentTaskError, match="outside 0..10"):
            _act(runtime, task, "speed", speed=11)
        _act(runtime, task, "speed", speed=7)
        assert runtime.finish(task).state == "succeeded"
    finally:
        runtime.close()
