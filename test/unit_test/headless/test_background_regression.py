"""Background regression runs: the spec, the agent's tools, the film, the checks, and one live run on Windows.

The stand-in desktop draws what was typed into it as a band of colour, so a
step changes the picture the way a real program's window would. The live test
starts a small Tk window on a real hidden desktop, lets a scripted agent type
and press Enter there, records a baseline, replays it, and checks the film.
"""
import json
import os
import subprocess  # nosec B404  # reason: the live test starts this interpreter on a literal script
import sys

import pytest
from PIL import Image

from je_auto_control.utils.agent.agent_loop import FakeAgentBackend
from je_auto_control.utils.background_regression import (
    AGENT_TOOLS, BackgroundRegressionError, load_spec, run_background_regression,
)
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.background_desktop.program_view import ProgramView
from je_auto_control.utils.background_desktop.window_tools import BackgroundTools
from je_auto_control.utils.background_regression.recorder import WindowRecorder

_SIZE = (64, 48)


class _Capture:
    def __init__(self, image, blank=False) -> None:
        self.image = image
        self.blank = blank

    def describe(self) -> dict:
        return {"window": 7, "blank": self.blank}


class _Desktop:
    """A desktop with one window whose picture shows how many characters were typed into it."""

    def __init__(self, windows=None) -> None:
        self.typed = ""
        self.calls = []
        self.closed = False
        self._windows = [{"window": 7, "title": "Editor - target", "rect": [0, 0, *_SIZE]}] if windows is None \
            else windows

    def launch(self, argv, working_directory=None, chromium=False, electron=False):
        self.calls.append(("launch", list(argv)))
        return {"pid": 1}

    def windows(self):
        return list(self._windows)

    def capture(self, window=None):
        shade = min(255, 40 * len(self.typed))
        return _Capture(Image.new("RGB", _SIZE, (shade, 80, 120)))

    def type_text(self, window, text):
        self.calls.append(("type", window, text))
        self.typed += text
        return {"characters": len(text)}

    def press_key(self, window, key):
        self.calls.append(("key", window, key))
        return {"key": key}

    def paste_text(self, window, text, key="ctrl+v", timeout=5.0):
        self.calls.append(("paste", window, text, key, timeout))
        return {"pasted": len(text)}

    def copy_text(self, window, key="ctrl+c", timeout=5.0):
        self.calls.append(("copy", window, key, timeout))
        return {"text": self.typed}

    def click(self, window, x, y, button="left", double=False):
        self.calls.append(("click", window, x, y, button, double))
        return {}

    def controls(self, window=None, max_depth=8, max_nodes=400):
        return [{"role": "edit", "name": "Body", "value": self.typed}]

    def close(self):
        self.closed = True
        return {"closed": True}


def _spec(**overrides) -> dict:
    spec = {"name": "editor typing", "launch": {"argv": ["editor.exe"]}, "window": "Editor",
            "agent": {"goal": "type hi", "backend": "scripted", "decisions": [
                {"tool": "AC_background_desktop_type", "input": {"session": "made-up", "text": "hi"}},
                {"tool": "AC_background_desktop_key", "input": {"key": "enter"}},
                {"stop": True, "message": "typed"}]},
            "record": {"fps": 20, "settle_seconds": 0, "min_frames": 1}}
    spec.update(overrides)
    return spec


def _run(tmp_path, spec, folder="run", desktop=None, **options):
    used = desktop or _Desktop()
    report = run_background_regression(spec, str(tmp_path / folder), desktop_factory=lambda _spec: used, **options)
    return report, used


def _check(report, name):
    return next(entry for entry in report["checks"] if entry["name"] == name)


# --- the spec ------------------------------------------------------------

def test_a_spec_file_is_read_with_its_paths_against_its_folder(tmp_path):
    (tmp_path / "spec.json").write_text(json.dumps(_spec(
        checks={"baseline": "golden", "compare": "steps", "masks": [[0, 0, 4, 4]]},
        launch={"argv": ["app.exe"], "working_directory": "work"})), encoding="utf-8")
    spec = load_spec(str(tmp_path / "spec.json"))
    assert spec.checks.baseline == str((tmp_path / "golden").resolve())
    assert spec.launch.working_directory == str((tmp_path / "work").resolve())
    assert spec.checks.masks == ((0, 0, 4, 4),)
    assert spec.file_name == "editor-typing"


@pytest.mark.parametrize("change, message", [
    ({"replay": "trajectory.jsonl"}, "not both"),
    ({"agent": None}, "either an agent"),
    ({"launch": {"argv": "editor.exe --one-string"}}, "not one command line"),
    ({"agent": {"goal": "x", "backend": "scripted"}}, "needs its decisions"),
    ({"agent": {"goal": "x", "backend": "gemini"}}, "agent.backend"),
    ({"checks": {"trajectory": {"forbiden_actions": []}}}, "unknown keys"),
    ({"checks": {"masks": [[1, 2, 3]]}}, "a mask is"),
    ({"checks": {"compare": "every"}}, "checks.compare"),
    ({"mode": "visible"}, "mode"),
    ({"agent": {"goal": "x", "backend": "google", "via": "api"}}, "goes through its CLI"),
    ({"agent": {"goal": "x", "via": "telepathy"}}, "agent.via"),
    ({"record": {"fps": 0}}, "record.fps"),
])
def test_a_wrong_spec_is_refused_and_says_why(change, message):
    spec = _spec(**change)
    if change.get("agent", "") is None:
        del spec["agent"]
    with pytest.raises(BackgroundRegressionError, match=message):
        load_spec(spec)


def test_a_model_is_asked_through_its_cli_unless_the_api_is_named():
    from je_auto_control.utils.agent.backends.cli import CliAgentBackend
    from je_auto_control.utils.background_regression.driver import make_backend
    agent = load_spec(_spec(agent={"goal": "type hi", "model": "opus"})).agent
    assert (agent.backend, agent.via) == ("anthropic", "cli")
    backend = make_backend(agent, "Editor")
    assert isinstance(backend, CliAgentBackend)
    assert backend._provider == "claude"
    assert all("session" not in tool["input_schema"]["properties"] for tool in backend._tools)
    assert [load_spec(_spec(agent={"goal": "x", "backend": family})).agent.backend
            for family in ("openai", "google")] == ["openai", "google"]
    assert load_spec(_spec(agent={"goal": "x", "via": "api"})).agent.via == "api"


def test_a_failing_backend_fails_the_drive_and_keeps_the_steps_taken(tmp_path):
    from je_auto_control.utils.agent.backends.base import AgentBackendError

    class _Breaks(FakeAgentBackend):
        def decide_next_action(self, goal, screenshot, history):
            if history:
                raise AgentBackendError("the claude CLI exited 1: not signed in")
            return super().decide_next_action(goal, screenshot, history)

    report, desktop = _run(tmp_path, _spec(), backend=_Breaks([{"tool": "AC_background_desktop_type",
                                                                   "input": {"text": "a"}}]))
    assert not report["passed"]
    assert "not signed in" in _check(report, "drive")["detail"]
    assert report["steps"] == 1
    assert desktop.typed == "a"
    assert (tmp_path / "run" / "recording.mp4").is_file()


def test_a_spec_path_outside_its_folder_the_working_folder_and_the_temporary_folder_is_refused():
    outside = "C:/Windows/System32" if sys.platform == "win32" else "/etc"
    for key, value in (("replay", outside), ("checks", {"baseline": outside})):
        spec = _spec(**{key: value})
        if key == "replay":
            del spec["agent"]
        with pytest.raises(BackgroundRegressionError, match="lies outside"):
            load_spec(spec)


# --- the agent's tools -----------------------------------------------------

def _tools(desktop, title="Editor"):
    view = ProgramView(desktop, title)
    assert view.find_main() is not None
    return BackgroundTools(view)


def test_the_agent_reaches_only_its_own_desktops_window_tools():
    desktop = _Desktop()
    tools = _tools(desktop)
    tools("AC_background_desktop_type", {"session": "someone-elses", "text": "a"})
    tools("AC_background_desktop_click", {"x": "3", "y": 4, "window": 7})
    assert desktop.calls == [("type", 7, "a"), ("click", 7, 3, 4, "left", False)]
    assert tools("AC_background_desktop_controls", {})["controls"][0]["value"] == "a"
    with pytest.raises(BackgroundDesktopError, match="not a tool of this run"):
        tools("AC_execute_process", {"argv": ["calc.exe"]})
    with pytest.raises(TypeError):
        tools("AC_background_desktop_type", {"text": "a", "speed": 3})
    with pytest.raises(BackgroundDesktopError, match="not a window of the program"):
        tools("AC_background_desktop_click", {"x": 1, "y": 1, "window": 9})
    assert "AC_background_desktop_launch" not in AGENT_TOOLS


def test_a_paste_and_a_copy_go_where_the_keys_go():
    desktop = _Desktop()
    tools = _tools(desktop)
    assert tools("AC_background_desktop_paste", {"text": "hi", "timeout": 2}) == {"pasted": 2}
    assert tools("AC_background_desktop_copy", {"window": 7, "key": "ctrl+insert"}) == {"text": ""}
    assert desktop.calls == [("paste", 7, "hi", "ctrl+v", 2.0), ("copy", 7, "ctrl+insert", 5.0)]


# --- the film ----------------------------------------------------------------

class _Writer:
    def __init__(self) -> None:
        self.frames = []
        self.released = False

    def write(self, frame) -> None:
        self.frames.append(frame.shape)

    def release(self) -> None:
        self.released = True


def test_the_film_keeps_real_time_one_size_and_counts_blank_and_failed_captures():
    now = [0.0]
    pictures = iter([(Image.new("RGB", (40, 30)), False), (Image.new("RGB", (80, 50)), True),
                     OSError("window gone")])

    def capture():
        picture = next(pictures)
        if isinstance(picture, Exception):
            raise picture
        return picture

    writer = _Writer()
    recorder = WindowRecorder(capture, "film.mp4", fps=10, writer_factory=lambda *_args: writer,
                              clock=lambda: now[0])
    recorder._take_one()                                        # the first picture fixes the size
    now[0] = 0.35
    recorder._take_one()                                        # four frames are due by 0.35 s
    recorder.mark("1. type")
    now[0] = 0.55
    recorder._take_one()                                        # a failed capture repeats the last picture
    stats = recorder.stats
    assert stats.frames == 6
    assert set(writer.frames) == {(30, 40, 3)}
    assert (stats.captures, stats.blank, stats.failures) == (2, 1, 1)
    assert stats.marks == [{"label": "1. type", "frame": 4, "seconds": 0.35}]
    assert "window gone" in stats.last_error


# --- whole runs --------------------------------------------------------------

def test_a_scripted_agent_runs_is_filmed_checked_and_reported(tmp_path):
    report, desktop = _run(tmp_path, _spec(checks={
        "controls_contain": ["hi"],
        "trajectory": {"required_actions": ["AC_background_desktop_type", "AC_background_desktop_key"],
                       "ordered": True}}))
    assert report["passed"], report["checks"]
    assert desktop.calls[:3] == [("launch", ["editor.exe"]), ("type", 7, "hi"), ("key", 7, "enter")]
    assert desktop.closed
    folder = tmp_path / "run"
    for name in ("recording.mp4", "steps.mp4", "report.json", "trajectory.jsonl", "step-01.png", "step-02.png",
                 "final.png"):
        assert (folder / name).is_file(), name
    assert json.loads((folder / "report.json").read_text(encoding="utf-8"))["passed"] is True
    assert [mark["label"] for mark in report["film"]["marks"]] == ["1. AC_background_desktop_type",
                                                                     "2. AC_background_desktop_key"]
    steps = [json.loads(line) for line in (folder / "trajectory.jsonl").read_text(encoding="utf-8").splitlines()]
    assert steps[0]["observation"] == {"frame": "step-01.png"}
    assert steps[-1]["action"] == {"stop": True, "message": "typed"}


def test_the_trajectory_records_the_note_each_decision_gave(tmp_path):
    spec = _spec()
    spec["agent"]["decisions"] = [
        {"tool": "AC_background_desktop_type", "input": {"text": "hi"}, "note": "the field is empty; typing"},
        {"stop": True, "success": True, "message": "typed", "note": "hi is shown"}]
    _run(tmp_path, spec)
    steps = [json.loads(line) for line in (tmp_path / "run" / "trajectory.jsonl").read_text(
        encoding="utf-8").splitlines()]
    assert [step.get("note") for step in steps] == ["the field is empty; typing", "hi is shown"]


def test_a_baseline_is_recorded_then_held_and_a_changed_picture_fails_with_a_diff(tmp_path):
    checks = {"baseline": str(tmp_path / "golden"), "compare": "steps"}
    recorded, _desktop = _run(tmp_path, _spec(checks=checks), "first", update_baseline=True)
    assert recorded["passed"], recorded["checks"]
    assert sorted(path.name for path in (tmp_path / "golden").iterdir()) == [
        "final.png", "step-01.png", "step-02.png", "trajectory.jsonl"]
    same, _desktop = _run(tmp_path, _spec(checks=checks), "second")
    assert same["passed"], same["checks"]
    other = _spec(checks=checks)
    other["agent"]["decisions"][0]["input"]["text"] = "hello"
    changed, _desktop = _run(tmp_path, other, "third")
    assert not changed["passed"]
    assert not _check(changed, "baseline:final.png")["passed"]
    assert (tmp_path / "third" / "diff-final.png").is_file()


def test_a_replay_plays_the_recorded_steps_and_a_refused_step_stays_refused(tmp_path):
    spec = _spec(checks={"baseline": str(tmp_path / "golden")})
    spec["agent"]["decisions"].insert(1, {"tool": "AC_execute_process", "input": {"argv": ["calc.exe"]}})
    recorded, _desktop = _run(tmp_path, spec, "first", update_baseline=True)
    assert "1 step error" in _check(recorded, "drive")["detail"]
    replay = _spec(replay=str(tmp_path / "golden" / "trajectory.jsonl"), checks={"baseline": str(tmp_path / "golden")})
    del replay["agent"]
    report, desktop = _run(tmp_path, replay, "replay")
    assert report["passed"], report["checks"]
    assert report["drive"] == "replay"
    assert [call[0] for call in desktop.calls] == ["launch", "type", "key"]


def test_a_backend_given_by_the_caller_drives_in_place_of_the_specs(tmp_path):
    backend = FakeAgentBackend([{"tool": "AC_background_desktop_type", "input": {"text": "xyz"}},
                                {"stop": True, "message": "done"}])
    report, desktop = _run(tmp_path, _spec(checks={"controls_contain": ["xyz"]}), backend=backend)
    assert report["passed"], report["checks"]
    assert desktop.typed == "xyz"


def test_a_window_that_never_opens_fails_the_run_and_still_closes_the_desktop(tmp_path):
    report, desktop = _run(tmp_path, _spec(ready_seconds=0.3), desktop=_Desktop(windows=[]))
    assert not report["passed"]
    assert report["checks"][0]["name"] == "setup"
    assert "no window titled with 'Editor'" in report["checks"][0]["detail"]
    assert desktop.closed
    assert (tmp_path / "run" / "report.json").is_file()


def test_the_run_is_an_executor_command_and_an_mcp_tool_marked_destructive():
    from je_auto_control.utils.executor.action_executor import executor
    from je_auto_control.utils.mcp_server.tools import build_default_tool_registry
    from je_auto_control.utils.rbac.command_review import OPERATOR_COMMANDS
    assert "AC_background_regression" in executor.known_commands()
    assert "AC_background_regression" in OPERATOR_COMMANDS
    tool = next(tool for tool in build_default_tool_registry() if tool.name == "ac_background_regression")
    assert tool.annotations.destructive


# --- live ----------------------------------------------------------------------

_TK_TARGET = '''
import tkinter as tk
root = tk.Tk(); root.title("ac-regression-target"); root.geometry("360x140+40+40")
entry = tk.Entry(root, font=("Segoe UI", 14)); entry.pack(fill="x"); entry.focus_set()
label = tk.Label(root, text="waiting", font=("Segoe UI", 14)); label.pack()
root.bind("<Return>", lambda _event: label.config(text="saved: " + entry.get()))
root.after(600000, root.destroy); root.mainloop()
'''


@pytest.mark.skipif(sys.platform != "win32", reason="the live run uses a hidden Windows desktop")
def test_a_live_agent_run_on_a_hidden_desktop_is_filmed_recorded_and_replayed(tmp_path):
    pytest.importorskip("tkinter")
    if subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tcl()"],  # nosec B603  # reason: literal
                      capture_output=True, timeout=30).returncode != 0:
        pytest.skip("this interpreter's Tk does not start")
    script = tmp_path / "target.py"
    script.write_text(_TK_TARGET, encoding="utf-8")
    golden = tmp_path / "golden"
    spec = {"name": "tk typing", "launch": {"argv": [sys.executable, str(script)]}, "window": "ac-regression-target",
            "agent": {"goal": "type hello and press Enter", "backend": "scripted", "decisions": [
                {"tool": "AC_background_desktop_type", "input": {"text": "hello"}},
                {"tool": "AC_background_desktop_key", "input": {"key": "enter"}},
                {"stop": True, "message": "saved"}]},
            "record": {"fps": 5, "settle_seconds": 0.5, "min_frames": 3, "max_blank_ratio": 0.0},
            "checks": {"baseline": str(golden), "compare": "steps", "tolerance_pct": 1.0}}
    recorded = run_background_regression(spec, str(tmp_path / "first"), update_baseline=True)
    assert recorded["passed"], recorded["checks"]
    with Image.open(tmp_path / "first" / "step-01.png") as typed, Image.open(golden / "step-02.png") as saved:
        assert typed.getbbox() is not None
        assert saved.size == typed.size
    replay = dict(spec, replay=str(golden / "trajectory.jsonl"))
    del replay["agent"]
    again = run_background_regression(replay, str(tmp_path / "again"))
    assert again["passed"], again["checks"]
    assert again["film"]["frames"] >= 3
    assert again["film"]["blank"] == 0
    assert (tmp_path / "again" / "steps.mp4").stat().st_size > 0


@pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("AUTOCONTROL_LIVE_AGENT_CLI"),
                    reason="a real model's CLI drives this: set AUTOCONTROL_LIVE_AGENT_CLI=anthropic|openai|google")
def test_a_real_model_reads_the_window_through_its_cli_and_meets_the_goal(tmp_path, monkeypatch):
    pytest.importorskip("tkinter")
    profile = os.environ.get("HOMEDRIVE", "") + os.environ.get("HOMEPATH", "")
    monkeypatch.setenv("USERPROFILE", profile)                 # the conftest's stand-in home has no CLI login
    monkeypatch.setenv("HOME", profile)
    script = tmp_path / "target.py"
    script.write_text(_TK_TARGET, encoding="utf-8")
    spec = {"name": "tk typing by a model", "launch": {"argv": [sys.executable, str(script)]},
            "window": "ac-regression-target",
            "agent": {"backend": os.environ["AUTOCONTROL_LIVE_AGENT_CLI"], "max_steps": 8,
                      "goal": "Type hello into the text field, then press Enter, so that the window shows "
                              "'saved: hello'."},
            "record": {"fps": 4, "settle_seconds": 0.5},
            "checks": {"trajectory": {"required_actions": ["AC_background_desktop_type"]}}}
    report = run_background_regression(spec, str(tmp_path / "run"))
    assert report["passed"], report["checks"]
    assert "saved: hello" in (report["message"] or ""), report["message"]       # read off the picture
