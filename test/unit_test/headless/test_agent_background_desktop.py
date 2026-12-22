"""Managed tasks on a hidden desktop of their own: the profile, the target, its helper and the host's side.

A stand-in desktop serves everything that has no need of a real one. The live test, on Windows, runs the
whole chain on small Tk programs: tasks side by side, one of whose programs hangs, one that is cancelled
and one whose profile is disabled, and nothing any of them started is left.
"""
from io import BytesIO
import json
import subprocess  # nosec B404  # reason: asks the system which processes run, with a literal argv
import sys
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from je_auto_control.utils.agent_runtime import AgentRuntime, AgentTaskSpec
from je_auto_control.utils.agent_runtime import background_desktop_native_target as native
from je_auto_control.utils.agent_runtime import background_desktop_target as managed
from je_auto_control.utils.agent_runtime.background_desktop_profile import BACKGROUND_DESKTOP_TOOLS
from je_auto_control.utils.agent_runtime.background_desktop_worker import BackgroundDesktopWorker
from je_auto_control.utils.agent_runtime.errors import AgentControlBusy, AgentEffectUnknown, AgentTaskError
from je_auto_control.utils.agent_runtime.jobs import WORKERS_VARIABLE, worker_count
from je_auto_control.utils.agent_runtime.model_tools import offered_tools
from je_auto_control.utils.agent_runtime.models import AgentTaskBudget
from je_auto_control.utils.agent_runtime.observation_refs import resolve_action
from je_auto_control.utils.agent_runtime.target_config import AgentTargetProfile
from je_auto_control.utils.agent_runtime.target_dispatch import fingerprint
from je_auto_control.utils.agent_runtime.target_factory import build_target
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopBusy, BackgroundDesktopTimeout
from je_auto_control.utils.process_memory.located_probe import ProgramProbeError
from je_auto_control.utils.process_memory.models import FailureReason

_PROGRAM = "C:\\tools\\editor.exe" if sys.platform == "win32" else "/opt/editor"
_ALL = tuple(sorted(BACKGROUND_DESKTOP_TOOLS))
_PROBE = {"program_probe": 1, "version": 1, "executable": {"name": "editor.exe", "sha256": "0" * 64},
          "fields": {"page": {"offset": "0x40", "type": "u32"}}}


def _profile(tools=_ALL, **settings):
    return AgentTargetProfile(name="editor", kind="background_desktop", allowed_tools=tuple(tools),
                              settings={"program": [_PROGRAM, "--new"], "window": "Editor", **settings})


def _spec(tools=_ALL, seconds=30.0, profile=None, **options):
    pinned = profile or _profile()
    return AgentTaskSpec(goal="write a line", target="editor", allowed_tools=tuple(tools),
                         success_criteria=({"kind": "actions_complete"},),
                         budget=AgentTaskBudget(action_seconds=seconds),
                         options={"target_profile": {"name": pinned.name, "digest": pinned.digest}, **options})


class _Desktop:
    """The program's one window on a stand-in desktop, and what was done to it."""

    def __init__(self):
        self.name, self.closed, self.calls = "ac-stand-in", 0, []
        self.shown, self.answering, self.disturbed, self.waited = True, True, False, []
        self.program = ()

    def launch(self, argv, working_directory=None, chromium=False, electron=False, unmodified=False):
        self.program, self.unmodified = (list(argv), working_directory, chromium, electron), unmodified
        return {"pid": 41}

    def wait_window(self, window=None, gone=False, control_text=None, timeout=10.0, _poll=0.1):
        self.waited.append((window, gone, control_text, timeout))
        if not self.shown:
            raise BackgroundDesktopTimeout("no window showed")
        return {"window": 7}

    def program_windows(self):
        return [{"window": 7, "title": "Editor", "pid": 41, "class_name": "W", "rect": [50, 60, 200, 100]}
                ] if self.shown else []

    windows = program_windows

    def processes(self):
        return [{"pid": 41, "running": self.shown, "exit_code": None}]

    def answers(self, _window):
        return self.answering

    def capture(self, _window=None):
        return SimpleNamespace(image=Image.new("RGB", (200, 100), (9, 9, 9)), blank=False, rect=(50, 60, 200, 100),
                               window=7, describe=lambda: {"window": 7})

    def controls(self, _window=None, _depth=8, _nodes=400):
        return [{"role": "button", "name": "Save", "value": None, "automation_id": "save", "enabled": True,
                 "rect": [10, 20, 40, 10], "center": [30, 25]},
                {"role": "edit", "name": "PIN", "value": None, "automation_id": "pin", "enabled": False,
                 "rect": [10, 40, 40, 10], "center": [30, 45], "password": True}]

    def click(self, window, x, y, button="left", double=False):
        self.calls.append(("click", window, x, y, button, double))
        return {"window": window}

    def type_text(self, window, text):
        self.calls.append(("type", window, text))
        return {"characters": len(text)}

    def watch_noninterference(self):
        desktop = self

        class Watch:
            evidence = SimpleNamespace(disturbed=False, detail="")

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.evidence = SimpleNamespace(disturbed=desktop.disturbed, detail="its window came to the front")
        return Watch()

    def close(self):
        self.closed += 1
        return {"closed": True}


@pytest.fixture
def desktop():
    return _Desktop()


def _opened(desktop, spec=None, **settings):
    target = managed.BackgroundDesktopTarget(open_desktop=lambda: desktop)
    target.bind(_profile(**settings).to_dict()["settings"])
    assert target.ready(spec or _spec()) == (True, "")
    return target


# --- what a profile may say -----------------------------------------------------

def test_a_profile_fills_in_what_it_leaves_out():
    settings = _profile().to_dict()["settings"]
    assert settings == {"program": [_PROGRAM, "--new"], "window": "Editor", "start_seconds": 20.0,
                        "chromium": False, "electron": False}


@pytest.mark.parametrize("settings", [
    {"program": "editor"}, {"program": []}, {"program": ["editor"]}, {"program": [_PROGRAM, 5]},
    {"program": [_PROGRAM, "a\x00b"]}, {"start_seconds": 0}, {"start_seconds": 301}, {"start_seconds": True},
    {"window": ""}, {"working_directory": "somewhere"}, {"chromium": 1}, {"chromium": True, "electron": True},
    {"mode": "offscreen"}, {"wake_display": True}, {"probe": "editor"}, {"probe": {**_PROBE, "program_probe": 2}},
    {"probe": {**_PROBE, "fields": {"page": {"address": 64, "type": "u32"}}}},
    {"probe": _PROBE, "state": {"schema": "editor", "version": 1, "fields": ["page"]},
     "steps": {"next": {"do": [{"tool": "AC_background_desktop_key", "arguments": {"key": "f5"}}],
                        "until": {"page": 2}}}},
])
def test_settings_that_could_mean_something_else_are_refused(settings):
    with pytest.raises(AgentTaskError):
        _profile(**settings)


def test_a_profile_names_neither_applications_nor_real_input():
    with pytest.raises(AgentTaskError):
        AgentTargetProfile(name="editor", kind="background_desktop", allowed_tools=("AC_click_mouse",),
                           settings={"program": [_PROGRAM]})
    with pytest.raises(AgentTaskError, match="name their program in settings"):
        AgentTargetProfile(name="editor", kind="background_desktop", allowed_tools=_ALL, apps=("notepad",),
                           settings={"program": [_PROGRAM]})


# --- the program on its desktop ---------------------------------------------------

def test_the_profiles_program_is_started_once_and_ended_with_the_target(desktop):
    target = _opened(desktop, working_directory=str(_PROGRAM).rsplit("editor", 1)[0])
    assert desktop.program[0] == [_PROGRAM, "--new"]
    first, desktop.program = desktop.program, ()
    assert first[2:] == (False, False)
    assert target.ready(_spec()) == (True, "") and desktop.program == ()
    target.cleanup()
    target.cleanup()
    assert desktop.closed == 1
    with pytest.raises(AgentTaskError, match="is not open"):
        target.observe()


def test_a_program_that_shows_no_window_leaves_no_desktop(desktop):
    desktop.shown = False
    target = managed.BackgroundDesktopTarget(open_desktop=lambda: desktop)
    target.bind(_profile(start_seconds=300).to_dict()["settings"])
    with pytest.raises(BackgroundDesktopTimeout):
        target.ready(_spec(seconds=10))
    assert desktop.closed == 1
    assert desktop.waited == [("Editor", False, None, 9.0)]       # inside the action's own time


def test_a_full_machine_keeps_the_task_waiting_for_its_turn():
    def full():
        raise BackgroundDesktopBusy("16 are open")
    target = managed.BackgroundDesktopTarget(open_desktop=full)
    target.bind(_profile().to_dict()["settings"])
    with pytest.raises(AgentControlBusy, match="16 are open"):
        target.ready(_spec())


def test_an_open_target_keeps_its_program_and_its_task(desktop):
    target = _opened(desktop)
    with pytest.raises(AgentTaskError, match="cannot change its program"):
        target.bind(_profile(window="Another").to_dict()["settings"])
    with pytest.raises(AgentTaskError, match="cannot change its task"):
        target.ready(_spec(seconds=5))


def test_an_observation_says_where_things_are_and_never_what_is_in_a_field(desktop):
    seen = _opened(desktop, _spec(vision=True)).observe()
    assert seen["windows"] == [{"window": 7, "title": "Editor", "rect": [50, 60, 200, 100]}]
    assert seen["elements"][0]["bounds"] == [10, 20, 40, 10] and seen["elements"][0]["name"] == "Save"
    assert seen["elements"][1]["name"] == "[redacted]" and seen["elements"][1]["is_password"]
    assert not any("value" in element for element in seen["elements"])
    assert seen["image"]["origin"] == [0, 0] and seen["image"]["coordinate_space"] == "program_picture"
    arguments, _evidence = resolve_action("AC_background_desktop_click", {}, {"element_index": 0}, seen)
    assert arguments == {"x": 30, "y": 25}
    arguments, _evidence = resolve_action("AC_background_desktop_click", {}, {"image_point": [30, 25]}, seen)
    assert arguments == {"x": 30, "y": 25}


def test_a_probes_fields_are_shown_as_help_and_never_as_proof(desktop):
    assert not _opened(desktop).observe().keys() & {"program_fields"} and desktop.unmodified is False
    target = _opened(desktop, probe=_PROBE)
    assert desktop.unmodified is True
    asked = []
    desktop.state = lambda probe: asked.append((probe.executable, probe.fields)) or SimpleNamespace(fields={"page": 3})
    assert target.observe()["program_fields"] == {"values": {"page": 3}, "proves_completion": False}
    assert asked == [("editor.exe", ("page",))]

    def refuse(probe):
        raise ProgramProbeError(FailureReason.UNSUPPORTED, f"another version than {probe.name!r}")
    desktop.state = refuse
    seen = target.observe()                             # the program can still be driven by what it shows
    assert seen["program_fields"] == {"unavailable": "another version than 'program'", "proves_completion": False}
    assert seen["windows"]


def test_a_closed_program_is_an_observation_not_an_error(desktop):
    target = _opened(desktop)
    desktop.shown = False
    seen = target.observe()
    assert seen["closed"] is True and seen["windows"] == [] and seen["elements"] == []


def test_a_stuck_program_is_named_as_such_before_anything_is_sent(desktop, monkeypatch):
    monkeypatch.setattr(managed, "ANSWER_S", 0.05)
    target = _opened(desktop)
    desktop.answering = False
    with pytest.raises(AgentTaskError, match="does not answer"):
        target.observe()
    with pytest.raises(AgentTaskError, match="does not answer"):
        target.perform("AC_background_desktop_type", {"text": "x"})
    assert desktop.calls == []


def test_only_granted_tools_reach_the_program_and_only_this_desktop(desktop):
    target = _opened(desktop, _spec(tools=("AC_background_desktop_type",)))
    assert target.perform("AC_background_desktop_type", {"text": "hi", "session": "someone-elses"}) == {
        "characters": 2}
    assert desktop.calls == [("type", 7, "hi")]
    for refused in ("AC_background_desktop_click", "AC_background_desktop_launch", "AC_click_mouse"):
        with pytest.raises(AgentTaskError):
            target.perform(refused, {"x": 1, "y": 1})
    with pytest.raises(AgentTaskError):
        target.validate_input({"kind": "key_press"})
    with pytest.raises(AgentTaskError):
        target.verify_browser({})


def test_a_wait_ends_before_the_actions_own_deadline(desktop):
    target = _opened(desktop, _spec(seconds=4))
    desktop.waited.clear()
    target.perform("AC_background_desktop_wait", {"control_text": "saved", "timeout": 500})
    assert desktop.waited[0][2] == "saved" and 2.0 < desktop.waited[0][3] <= 3.0


def test_an_action_that_reached_the_users_desktop_is_not_accepted(desktop):
    target = _opened(desktop)
    desktop.disturbed = True
    with pytest.raises(AgentEffectUnknown, match="its window came to the front"):
        target.perform("AC_background_desktop_type", {"text": "x"})


# --- the helper process ---------------------------------------------------------------

def _payload(profile=None, spec=None):
    profile = profile or _profile()
    return {"spec": (spec or _spec(profile=profile)).to_dict(), "owner": {}, "profile": profile.to_dict()}


@pytest.fixture
def worker(desktop, monkeypatch):
    from je_auto_control.utils.agent_runtime import background_desktop_worker, target_config
    for module in (background_desktop_worker, target_config):       # the stand-in desktop needs no Windows
        monkeypatch.setattr(module, "check_host_platform", lambda _profile: None)
    result = BackgroundDesktopWorker(BytesIO(), BytesIO(), target=managed.BackgroundDesktopTarget(
        open_desktop=lambda: desktop))
    yield result
    result.close()


def test_the_helper_serves_its_own_task_and_closes_the_desktop_when_told(worker, desktop):
    assert worker._dispatch("bootstrap", {})["background_desktop"] == 1
    assert worker._dispatch("configure", _payload())["ready"]
    assert worker._dispatch("observe", {})["identity"]["desktop"] == "ac-stand-in"
    assert worker._dispatch("perform", {"tool": "AC_background_desktop_type", "arguments": {"text": "a"}})
    assert worker._dispatch("cleanup", {"keys": [], "buttons": []}) == {"cleaned": True}
    assert desktop.closed == 1


@pytest.mark.parametrize("change", ["kind", "name", "digest", "tools"])
def test_the_helper_opens_nothing_for_a_task_that_is_not_its_profiles(worker, desktop, change, tmp_path):
    payload = _payload()
    if change == "kind":
        payload["profile"] = AgentTargetProfile(name="editor", kind="files", allowed_tools=(), roots=(str(tmp_path),),
                                                settings={}).to_dict()
    elif change == "name":
        payload["spec"]["target"] = "another"
    elif change == "digest":
        payload["spec"]["options"]["target_profile"]["digest"] = "0" * 64
    else:
        payload["spec"]["allowed_tools"] = ["AC_background_desktop_launch"]
    with pytest.raises(AgentTaskError):
        worker._dispatch("configure", payload)
    assert desktop.program == ()


@pytest.mark.parametrize("operation", ["verify_browser", "retire_browser", "perform_grounded", "probe_browser"])
def test_the_helper_refuses_what_belongs_to_other_targets(worker, operation):
    worker._dispatch("configure", _payload())
    with pytest.raises(AgentTaskError, match="unavailable on a background desktop"):
        worker._dispatch(operation, {})
    with pytest.raises(AgentTaskError, match="holds no keys"):
        worker._dispatch("cleanup", {"keys": [{"key": "a"}], "buttons": []})


# --- the host's side --------------------------------------------------------------------

@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(native.Path, "home", lambda: tmp_path)
    return tmp_path


def test_each_profile_has_a_lock_of_its_own_and_never_the_users_desktops(home):
    one, other = build_target(_profile()), build_target(_profile(window="Another"))
    assert isinstance(one, native.NativeBackgroundDesktopTarget)
    assert one._resource_path != other._resource_path
    assert "background-desktop-" in str(one._resource_path)
    assert one.supports_readonly_completion is False and one._requires_presence(_spec()) is False
    with pytest.raises(AgentTaskError, match="cannot send desktop input"):
        one._input({"kind": "key_press", "key": "a"})


def test_no_helper_is_started_while_the_machine_is_full(home, monkeypatch):
    target = build_target(_profile())
    monkeypatch.setattr(native, "slot_free", lambda: False)
    monkeypatch.setattr(target, "_launch", lambda *_: pytest.fail("no helper may start"))
    with pytest.raises(AgentControlBusy, match="as it allows"):
        target._ensure()


def test_a_picture_that_changes_does_not_make_an_action_stale_and_a_window_does(home):
    target = build_target(_profile())
    seen = {"windows": [{"window": 7}], "elements": [], "image": {"data": "caret on"}}
    assert fingerprint(target, seen) == fingerprint(target, {**seen, "image": {"data": "caret off"}})
    assert fingerprint(target, seen) != fingerprint(target, {**seen, "windows": [{"window": 8}]})
    fields = {"program_fields": {"values": {"frame": 7}, "proves_completion": False}}
    assert fingerprint(target, seen) == fingerprint(target, {**seen, **fields})    # no revision: grounds nothing


def test_a_model_is_offered_the_tools_without_the_session_they_are_bound_to():
    tools = {tool["function"]["name"]: tool["function"]["parameters"] for tool in offered_tools(_ALL)}
    assert set(tools) == set(_ALL)
    assert not any("session" in parameters["properties"] for parameters in tools.values())
    assert "observed_target" in tools["AC_background_desktop_click"]["properties"]
    assert "session" not in json.dumps([parameters.get("required", []) for parameters in tools.values()])


def test_how_many_tasks_run_at_once_is_asked_for_or_set(monkeypatch):
    monkeypatch.delenv(WORKERS_VARIABLE, raising=False)
    assert worker_count() == 4 and worker_count(12) == 12
    monkeypatch.setenv(WORKERS_VARIABLE, "8")
    assert worker_count() == 8 and worker_count(2) == 2
    for wrong in ("0", "33", "some"):
        monkeypatch.setenv(WORKERS_VARIABLE, wrong)
        with pytest.raises(AgentTaskError, match="from 1 to 32"):
            worker_count()


# --- the whole chain, on real hidden desktops ------------------------------------------------

_EDITOR = '''
import pathlib, sys, time, tkinter as tk
title, saved, hangs = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3] == "hangs"
root = tk.Tk(); root.title(title); root.geometry("320x160+40+40")
entry = tk.Entry(root, width=30); entry.pack(); entry.focus_set()
def save(_event=None):
    while hangs: time.sleep(1)
    saved.write_text(entry.get(), encoding="utf-8")
root.bind("<Control-s>", save); root.after(90000, root.destroy); root.mainloop()
'''
_WRITE = ("AC_background_desktop_type", "AC_background_desktop_key")


def _running(mark):
    query = ("@(Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%'\" | "
             f"Where-Object {{ $_.CommandLine -like '*{mark}*editor.py*' }}).Count")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", query],  # nosec B603 B607  # reason: literal
                          capture_output=True, text=True, timeout=60, check=False)
    return int(done.stdout.strip() or 0)


def _live_task(runtime, folder, name, hangs=False):
    saved = folder / f"{name}.txt"
    title = f"ac-managed-{folder.name}-{name}"
    runtime.target_profiles.control("register", {
        "name": name, "kind": "background_desktop", "roots": [str(folder)], "allowed_tools": list(_WRITE),
        "settings": {"program": [sys.executable, str(folder / "editor.py"), title, str(saved),
                                 "hangs" if hangs else "works"], "window": title, "start_seconds": 60}})
    return runtime.submit({
        "goal": "save a line", "target": name, "mode": "external", "roots": [str(folder)],
        "allowed_tools": list(_WRITE), "budget": {"action_seconds": 60, "wall_seconds": 300},
        "success_criteria": [{"kind": "file_text", "path": str(saved), "value": f"line of {name}"}]}).task_id


def _act(runtime, task, tool, **arguments):
    seen = runtime.observe(task)
    return runtime.act(task, {"tool": f"AC_background_desktop_{tool}", "observation_id": seen.observation_id,
                              "arguments": arguments})


@pytest.mark.skipif(sys.platform != "win32", reason="opens real hidden desktops")
def test_tasks_side_by_side_finish_past_one_that_hangs_and_leave_nothing_running(tmp_path):
    if subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                      capture_output=True, check=False).returncode:
        pytest.skip("this Python has no working Tk")
    folder = tmp_path.resolve()
    (folder / "editor.py").write_text(_EDITOR, encoding="utf-8")
    runtime = AgentRuntime(folder / "runtime.sqlite")
    try:
        tasks = {name: _live_task(runtime, folder, name, hangs=name == "hung")
                 for name in ("first", "hung", "second", "stopped", "disabled")}
        for name, task in tasks.items():                       # all five programs are open from here on
            _act(runtime, task, "type", text=f"line of {name}")
        assert _running(folder.name) >= 5
        for name in ("first", "hung", "second"):
            _act(runtime, tasks[name], "key", key="ctrl+s")
        for name in ("first", "second"):
            assert runtime.finish(tasks[name]).state == "succeeded"
            assert (folder / f"{name}.txt").read_text(encoding="utf-8") == f"line of {name}"
        with pytest.raises(AgentTaskError, match="does not answer"):
            runtime.observe(tasks["hung"])
        assert runtime.cancel(tasks["stopped"]).state == "cancelled"
        runtime.target_profiles.control("disable", {"name": "disabled"})
        assert runtime.get(tasks["disabled"]).state == "paused"
        assert not (folder / "hung.txt").exists()
    finally:
        runtime.close()
    deadline = time.monotonic() + 20
    while _running(folder.name) and time.monotonic() < deadline:
        time.sleep(0.2)
    assert _running(folder.name) == 0
