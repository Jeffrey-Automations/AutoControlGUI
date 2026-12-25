"""Run a regression on a background desktop: launch, let the agent drive while the program is filmed, check it all.

One call does the whole round, and the user's own desktop is never touched:

1. a background desktop is opened (``hidden``, or ``offscreen`` for programs
   that draw through the GPU) and the program under test launched on it;
2. its windows, composed into one picture (see
   :mod:`je_auto_control.utils.background_desktop.program_view`), are
   filmed from that desktop into ``recording.mp4`` for the whole run, each
   step marked at its moment; once the program has closed, the picture says so
   and the run goes on;
3. the agent drives it through the background tools alone (see
   :mod:`.driver`), or a trajectory an earlier run wrote is replayed; the
   picture after every step is kept (``step-NN.png``) and the steps are
   written as ``trajectory.jsonl``;
4. the run is checked (see :mod:`.checks`): the agent said the goal was met,
   the film plays back whole and is not blank, the program's controls hold the
   expected text, the steps meet a rubric, the pictures match a baseline, and,
   where the spec asks, the program has exited (or still runs) at the end;
5. ``steps.mp4`` (each step's picture, captioned and coloured by its outcome)
   and ``report.json`` are written, and the desktop is closed, killing what
   was launched there.
"""
import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from je_auto_control.utils.agent.agent_loop import AgentBackend, AgentBudget, AgentLoop, AgentResult
from je_auto_control.utils.background_regression import checks as run_checks
from je_auto_control.utils.background_desktop.desktop import DEFAULT_MAX_DEPTH, DEFAULT_MAX_NODES
from je_auto_control.utils.background_desktop.program_view import ProgramView
from je_auto_control.utils.background_desktop.window_tools import BackgroundTools
from je_auto_control.utils.background_regression.driver import make_backend
from je_auto_control.utils.background_regression.errors import BackgroundRegressionError
from je_auto_control.utils.background_regression.recorder import WindowRecorder, WriterFactory
from je_auto_control.utils.background_regression.spec import RegressionSpec, load_spec
from je_auto_control.utils.exception.control_signals import raise_if_run_interrupted
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: The folder runs are written under when no output directory is given.
DEFAULT_OUTPUT_FOLDER = "background_regression"
_POLL_SECONDS = 0.2
#: How long a new window may take to draw its first picture before the run goes on without it.
_FIRST_PICTURE_SECONDS = 5.0
#: How long a step's picture may keep changing (the program still drawing) before it is kept as it is.
_STILL_SECONDS = 3.0
#: The share of pixels that may change between two looks and the picture still count as still (a caret).
_STILL_SHARE = 0.005
_STILL_PIXEL_THRESHOLD = 16
_SECONDS_PER_STEP = 2.0
_STEP_VIDEO_FPS = 10
_CAPTION_ARGUMENTS = 60
#: How long a run whose program must have exited waits for its processes to end once the steps are done.
_EXIT_GRACE_SECONDS = 10.0
#: How long a program's state may take to become what the run is held to once the steps are done.
_STATE_GRACE_SECONDS = 10.0
#: What one step of a replay may raise and still leave the run to go on (as the agent loop records them).
_STEP_ERRORS = (AutoControlException, TypeError, ValueError, RuntimeError, OSError, LookupError, AttributeError)


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _run_folder(spec: RegressionSpec, output_directory: Optional[str]) -> Path:
    if output_directory:
        folder = Path(output_directory).expanduser()
    else:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        folder = Path.cwd() / DEFAULT_OUTPUT_FOLDER / f"{spec.file_name}-{stamp}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder.resolve()


def _default_desktop(spec: RegressionSpec) -> Any:
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    return BackgroundDesktop(None, spec.mode, spec.wake_display)


def _caption(index: int, action: Dict[str, Any]) -> str:
    if action.get("stop"):
        success = action.get("success")
        said = "" if success is None else (" (goal met)" if success else " (goal not met)")
        return f"{index}. stop{said}: {action.get('message') or ''}"
    arguments = json.dumps(action.get("input") or {}, ensure_ascii=False, default=str)
    if len(arguments) > _CAPTION_ARGUMENTS:
        arguments = arguments[:_CAPTION_ARGUMENTS - 1] + "…"
    return f"{index}. {str(action.get('tool', '')).replace('AC_background_desktop_', '')} {arguments}"


class _Guarded(AgentBackend):
    """Ends the agent's run with what went wrong when its backend fails (a CLI not signed in, a timeout).

    The loop then keeps the steps taken so far and the run is still filmed,
    checked and reported, its ``drive`` check failed with the backend's error,
    where a raised error would have lost them all.
    """

    def __init__(self, backend: AgentBackend) -> None:
        self._backend = backend

    def decide_next_action(self, goal: str, screenshot: Optional[bytes], history: Any) -> Dict[str, Any]:
        try:
            return self._backend.decide_next_action(goal, screenshot, history)
        except (AutoControlException, OSError, ValueError) as error:
            raise_if_run_interrupted(error)
            return {"backend_error": f"{type(error).__name__}: {error}"}


@dataclass
class _Drive:
    """How the driving went: whether it passed, the agent's (or the replay's) message, the steps, and why not."""

    passed: bool
    message: Optional[str]
    trajectory: List[Dict[str, Any]] = field(default_factory=list)
    note: str = ""


def _agent_verdict(result: AgentResult, scripted: bool) -> Tuple[bool, str]:
    """Whether the agent's run met the goal, and a note on why it did not.

    A model must say so: its stop's ``success`` is true. A stop that does not say counts as not met for a
    model, and as met for scripted decisions (written before ``success`` existed).
    """
    stop = result.steps[-1] if result.steps and result.steps[-1].tool is None else None
    if not result.succeeded or stop is None:
        return False, ""
    if stop.success is None:
        if scripted:
            return True, ""
        return False, "the model stopped without saying whether the goal was met (no success in its stop)"
    if not stop.success:
        return False, "the model says the goal was not met"
    return True, ""


class _Run:
    """One run's state: the desktop, the program's windows, the film and the steps taken."""

    def __init__(self, spec: RegressionSpec, folder: Path, desktop: Any,
                 writer_factory: Optional[WriterFactory]) -> None:
        self.spec = spec
        self.folder = folder
        self.desktop = desktop
        self.writer_factory = writer_factory
        self.view = ProgramView(desktop, spec.window)
        self.window: Dict[str, Any] = {}
        self.tools: Optional[BackgroundTools] = None
        self.recorder: Optional[WindowRecorder] = None
        self.frames: List[str] = []

    # --- the program and its window ----------------------------------

    def start_program(self) -> None:
        launch = self.spec.launch
        self.desktop.launch(list(launch.argv), launch.working_directory, launch.chromium, launch.electron)
        self.window = self._wait_for_window()
        self.tools = BackgroundTools(self.view)
        self._wait_for_first_picture()

    def _wait_for_first_picture(self) -> None:
        """Give a window that just opened the moment it takes to draw, so the film does not start blank.

        A window that never draws on this desktop (it paints through the GPU on a hidden one) is filmed
        as it is after the wait; the film's blank check then says so.
        """
        deadline = time.monotonic() + _FIRST_PICTURE_SECONDS
        while time.monotonic() < deadline and self.capture()[1]:
            time.sleep(_POLL_SECONDS)

    def _wait_for_window(self) -> Dict[str, Any]:
        """The program's window the spec names (exactly, else by part of its title), once it shows."""
        deadline = time.monotonic() + self.spec.ready_seconds
        while True:
            window = self.view.find_main()
            if window is not None or time.monotonic() >= deadline:
                break
            time.sleep(_POLL_SECONDS)
        if window is None:
            wanted = f"titled with {self.spec.window!r}" if self.spec.window else "with a title"
            raise BackgroundRegressionError(f"no window {wanted} opened in {self.spec.ready_seconds:g} s; "
                                            f"the program shows {self.view.windows()}")
        return window

    def capture(self) -> Tuple[Any, bool]:
        """The program's picture and whether it drew nothing (a closed program's picture is not blank)."""
        picture = self.view.picture()
        return picture.image, bool(picture.blank)

    def screenshot(self) -> Optional[bytes]:
        """The picture the agent is shown: its x / y are then routed through this picture's frame."""
        import io
        buffer = io.BytesIO()
        self.view.picture(shown=True).image.save(buffer, format="PNG")
        return buffer.getvalue()

    def _still_picture(self) -> Any:
        """The window's picture once it stops changing, or as it is when it keeps changing past the limit."""
        deadline = time.monotonic() + _STILL_SECONDS
        picture = self.capture()[0]
        while time.monotonic() < deadline:
            time.sleep(_POLL_SECONDS)
            following = self.capture()[0]
            if _alike(picture, following):
                return following
            picture = following
        return picture

    def keep_picture(self, name: str) -> str:
        """Save the window's picture once it has settled; a window gone (the program closed) saves none."""
        time.sleep(self.spec.record.settle_seconds)
        try:
            self._still_picture().save(self.folder / name, format="PNG")
        except (AutoControlException, OSError, RuntimeError, ValueError) as error:
            raise_if_run_interrupted(error)
            autocontrol_logger.warning(f"background regression {self.spec.name}: no picture {name}: {error!r}")
        return name

    def _started(self) -> Tuple[BackgroundTools, WindowRecorder]:
        if self.tools is None or self.recorder is None:
            raise BackgroundRegressionError("the run drives its program only once it is launched and filmed")
        return self.tools, self.recorder

    # --- driving -----------------------------------------------------

    def act(self, tool: str, arguments: Dict[str, Any]) -> Any:
        """One tool call of the agent or the replay; the picture after it is kept and the film marked."""
        tools, recorder = self._started()
        try:
            return tools(tool, arguments)
        finally:
            self.frames.append(self.keep_picture(run_checks.step_frame(len(self.frames) + 1)))
            recorder.mark(f"{len(self.frames)}. {tool}")

    def drive_agent(self, backend: Optional[AgentBackend]) -> _Drive:
        agent = self.spec.agent
        if agent is None:
            raise BackgroundRegressionError("this spec replays a trajectory; it has no agent")
        guarded = _Guarded(make_backend(agent, str(self.window.get("title")), backend))
        loop = AgentLoop(guarded, tool_runner=self.act,
                         screenshot_fn=self.screenshot,
                         budget=AgentBudget(max_steps=agent.max_steps, wall_seconds=agent.wall_seconds))
        result = loop.run(agent.goal)
        passed, note = _agent_verdict(result, agent.backend == "scripted")
        return _Drive(passed, result.final_message, self._agent_trajectory(result), note)

    def _agent_trajectory(self, result: AgentResult) -> List[Dict[str, Any]]:
        trajectory: List[Dict[str, Any]] = []
        dispatched = 0
        for step in result.steps:
            entry: Dict[str, Any] = {"step": len(trajectory)}
            if step.tool is None:
                entry["action"] = {"stop": True, "message": step.stop_reason}
                if step.success is not None:
                    entry["action"]["success"] = step.success
            else:
                entry["action"] = {"tool": step.tool, "input": _json_safe(step.arguments)}
                if step.arguments is not None:
                    dispatched += 1
                    entry["observation"] = {"frame": run_checks.step_frame(dispatched)}
                entry["result"] = _json_safe(step.result)
                if step.error:
                    entry["error"] = step.error
            if step.note:
                entry["note"] = step.note
            trajectory.append(entry)
        return trajectory

    def drive_replay(self) -> _Drive:
        from je_auto_control.utils.agent_replay import from_jsonl
        path = Path(str(self.spec.replay))
        if not path.is_file():
            raise BackgroundRegressionError(f"no trajectory to replay at {path}")
        trajectory: List[Dict[str, Any]] = []
        for recorded in from_jsonl(path.read_text(encoding="utf-8")):
            action = dict(recorded.get("action") or {})
            entry: Dict[str, Any] = {"step": len(trajectory), "action": action}
            if not action.get("stop"):
                self._replay_one(action, entry)
                if "error" in recorded:
                    entry["error_recorded"] = True
            trajectory.append(entry)
        return _Drive(not _new_errors(trajectory), f"replayed {len(trajectory)} steps of {path.name}", trajectory)

    def _replay_one(self, action: Dict[str, Any], entry: Dict[str, Any]) -> None:
        try:
            entry["result"] = _json_safe(self.act(str(action.get("tool")), dict(action.get("input") or {})))
        except _STEP_ERRORS as error:
            raise_if_run_interrupted(error)
            entry["error"] = f"{type(error).__name__}: {error}"
        entry["observation"] = {"frame": self.frames[-1]}

    # --- the round ---------------------------------------------------

    def execute(self, backend: Optional[AgentBackend], update_baseline: bool) -> Dict[str, Any]:
        started = time.monotonic()
        self.start_program()
        self.recorder = WindowRecorder(self.capture, str(self.folder / "recording.mp4"), self.spec.record.fps,
                                       self.writer_factory)
        self.recorder.start()
        try:
            drive = self.drive_agent(backend) if self.spec.agent is not None else self.drive_replay()
            self.keep_picture(run_checks.FINAL_FRAME)
        finally:
            stats = self.recorder.stop()
        (self.folder / run_checks.TRAJECTORY_FILE).write_text(_to_jsonl(drive.trajectory), encoding="utf-8")
        results = self._checks(drive, stats, update_baseline)
        report = {"drive": "agent" if self.spec.agent is not None else "replay", "message": drive.message,
                  "steps": len(self.frames), "film": stats.to_dict(), "checks": results,
                  "window": {"window": self.window.get("window"), "title": self.window.get("title")},
                  "windows": list(self.view.followed), "elapsed_s": round(time.monotonic() - started, 3)}
        report["step_video"] = self._step_video(drive.trajectory, all(entry["passed"] for entry in results))
        return report

    def _step_video(self, trajectory: List[Dict[str, Any]], passed: bool) -> Optional[str]:
        """``steps.mp4``: each step's picture captioned; None when no picture was kept or it could not be written."""
        steps = [{"image": self.folder / entry["observation"]["frame"], "caption": _caption(index, entry["action"]),
                  "status": "error" if "error" in entry else "ok"}
                 for index, entry in enumerate(trajectory, 1) if "observation" in entry]
        steps.append({"image": self.folder / run_checks.FINAL_FRAME,
                      "caption": f"{self.spec.name}: {'passed' if passed else 'FAILED'}",
                      "status": "ok" if passed else "error"})
        steps = [step for step in steps if step["image"].is_file()]
        if not steps:
            return None
        from je_auto_control.utils.video_report import write_step_video
        path = self.folder / "steps.mp4"
        try:
            write_step_video(steps, str(path), fps=_STEP_VIDEO_FPS, seconds_per_step=_SECONDS_PER_STEP)
        except (OSError, ValueError, ImportError) as error:
            autocontrol_logger.warning(f"background regression {self.spec.name}: no steps.mp4: {error!r}")
            return None
        return str(path)

    def _checks(self, drive: _Drive, stats: Any, update_baseline: bool) -> List[Dict[str, Any]]:
        spec = self.spec.checks
        results = [run_checks.drive_check(drive.passed, drive.message, _new_errors(drive.trajectory), drive.note)]
        results += run_checks.film_checks(stats, self.spec.record)
        if spec.controls_contain:
            results.append(self._controls_check())
        if spec.trajectory:
            results.append(run_checks.trajectory_check(drive.trajectory, spec.trajectory))
        if spec.program_exits is not None:
            results.append(self._exit_check(spec.program_exits))
        if spec.state is not None:
            results.append(self._state_check(spec.state))
        if update_baseline:
            return results + run_checks.record_baseline(spec, self.folder, len(self.frames))
        return results + run_checks.baseline_checks(spec, self.folder, len(self.frames))

    def _controls_check(self) -> Dict[str, Any]:
        try:
            controls = self.view.controls(DEFAULT_MAX_DEPTH, DEFAULT_MAX_NODES)
        except (AutoControlException, OSError, RuntimeError, ImportError) as error:
            return run_checks.check("controls_contain", False, f"could not read the controls: {error}")
        return run_checks.controls_check(controls, self.spec.checks.controls_contain)

    def _state_check(self, wanted: Dict[str, Any]) -> Dict[str, Any]:
        """The state the program publishes holds the wanted values, or comes to hold them in a moment."""
        try:
            state = self.desktop.state(wanted, timeout=_STATE_GRACE_SECONDS)
        except (AutoControlException, OSError) as error:
            return run_checks.check("state", False, str(error))
        return run_checks.check("state", True, f"the program says {wanted} at revision {state.revision}")

    def _program_state(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """The program's windows shown now, and its launched processes (none listed on a desktop without them)."""
        listed = getattr(self.desktop, "processes", None)
        return self.view.windows(), list(listed()) if callable(listed) else []

    def _exit_check(self, wanted: bool) -> Dict[str, Any]:
        """The program has exited by the end (``wanted``), or still runs; an exit is waited for a moment."""
        deadline = time.monotonic() + (_EXIT_GRACE_SECONDS if wanted else 0.0)
        while True:
            windows, processes = self._program_state()
            exited = run_checks.program_exited(windows, processes)
            if exited == wanted or time.monotonic() >= deadline:
                return run_checks.exit_check(wanted, windows, processes)
            time.sleep(_POLL_SECONDS)


def _alike(first: Any, second: Any) -> bool:
    """Whether two pictures of the window differ in no more than a caret's worth of pixels."""
    if first.size != second.size:
        return False
    from PIL import ImageChops
    changed = ImageChops.difference(first.convert("RGB"), second.convert("RGB")).convert("L")
    differing = changed.point(lambda value: 255 if value > _STILL_PIXEL_THRESHOLD else 0).histogram()[255]
    return differing <= first.size[0] * first.size[1] * _STILL_SHARE


def _new_errors(trajectory: List[Dict[str, Any]]) -> List[str]:
    """The steps' errors, less those a replayed step also had when it was recorded (a refused tool stays one)."""
    return [entry["error"] for entry in trajectory if "error" in entry and not entry.get("error_recorded")]


def _to_jsonl(trajectory: List[Dict[str, Any]]) -> str:
    from je_auto_control.utils.agent_replay import to_jsonl
    return to_jsonl(trajectory) + ("\n" if trajectory else "")


def _report(spec: RegressionSpec, folder: Path, body: Dict[str, Any]) -> Dict[str, Any]:
    results = body.get("checks") or []
    report = {"name": spec.name, "passed": bool(results) and all(entry["passed"] for entry in results),
              "mode": spec.mode, "folder": str(folder), "video": str(folder / "recording.mp4"),
              "trajectory": str(folder / run_checks.TRAJECTORY_FILE), "report": str(folder / "report.json"),
              **body}
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str),
                                        encoding="utf-8")
    return report


def run_background_regression(spec: Any, output_directory: Optional[str] = None, update_baseline: bool = False,
                              *, backend: Optional[AgentBackend] = None,
                              desktop_factory: Optional[Callable[[RegressionSpec], Any]] = None,
                              writer_factory: Optional[WriterFactory] = None) -> Dict[str, Any]:
    """Run one regression on a background desktop and check it; returns the report also saved as report.json.

    ``spec`` is a JSON object, the path of a file holding one, or a
    :class:`~.spec.RegressionSpec`. ``update_baseline`` records this run's
    pictures and trajectory as the baseline instead of comparing with it.
    ``backend`` drives the run in place of the spec's agent backend (any
    :class:`~je_auto_control.utils.agent.agent_loop.AgentBackend`).
    """
    regression = load_spec(spec)
    folder = _run_folder(regression, output_directory)
    desktop = (desktop_factory or _default_desktop)(regression)
    try:
        body = _Run(regression, folder, desktop, writer_factory).execute(backend, bool(update_baseline))
    except (AutoControlException, OSError) as error:
        raise_if_run_interrupted(error)
        body = {"checks": [run_checks.check("setup", False, f"{type(error).__name__}: {error}")]}
    finally:
        desktop.close()
    return _report(regression, folder, body)
