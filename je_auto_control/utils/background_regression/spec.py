"""A background regression run described as plain data: what to launch, who drives it, what is checked.

A spec is a JSON object (or a file holding one), so it lives beside a project's
other action files and comes the same way from a script, an executor command,
the MCP server or the GUI::

    {
      "name": "editor-typing",
      "mode": "hidden",
      "launch": {"argv": ["python", "editor.py"]},
      "window": "My Editor",
      "agent": {"goal": "Type hello and save", "backend": "anthropic"},
      "record": {"fps": 4},
      "checks": {"controls_contain": ["hello"], "baseline": "baseline"}
    }

``checks.program_exits`` (``true``: the program must have exited by the end,
as when closing it is the goal; ``false``: it must still run) is checked
only when it is given. ``checks.state`` (``{"saved": true}``) holds the state
the program publishes (:mod:`je_auto_control.utils.state_page`) to those very
values at the end.

Exactly one of ``agent`` (a model, or ``"backend": "scripted"`` with its
``decisions``, drives the program) and ``replay`` (a trajectory an earlier
run wrote is played again) says who drives it. A model is asked through its
own CLI in print mode unless ``"via": "api"``: ``anthropic`` runs Claude Code
(``claude -p``), ``openai`` runs ``codex exec``, ``google`` runs ``agy -p`` (Antigravity CLI),
each signed in its own way and shown every picture of the window. Without a
``backend`` an agent with ``decisions`` is scripted and any other is
``anthropic``. Relative paths are read against the spec file's folder, and
every path must lie inside that folder, the working folder or the temporary
folder.
"""
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from je_auto_control.utils.background_regression.errors import BackgroundRegressionError

#: The agent backends a spec may name: scripted decisions, or a model's family.
BACKENDS = ("scripted", "anthropic", "openai", "google")
#: How a model is asked: its own CLI in print mode (the default), or its API.
VIA = ("cli", "api")
#: The CLI each model family is asked through.
FAMILY_CLI = {"anthropic": "claude", "openai": "codex", "google": "agy"}
_API_FAMILIES = ("anthropic", "openai")
#: What a baseline compares: the last picture only, or the picture after every step too.
COMPARE_WHAT = ("final", "steps")
_MODES = ("hidden", "offscreen")
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
_DEFAULT_FPS = 4.0
_DEFAULT_READY_SECONDS = 20.0
_DEFAULT_MAX_STEPS = 25
_DEFAULT_WALL_SECONDS = 600.0
_DEFAULT_CLI_TIMEOUT_S = 300.0
_DEFAULT_SETTLE_SECONDS = 0.5
_DEFAULT_MIN_FRAMES = 3
_DEFAULT_MAX_BLANK_RATIO = 0.5
_DEFAULT_TOLERANCE_PCT = 1.0
_DEFAULT_PIXEL_THRESHOLD = 16
_MASK_SIDES = 4


@dataclass(frozen=True)
class LaunchSpec:
    """The program under test: an argv list (no shell) and how the background desktop starts it."""

    argv: Tuple[str, ...]
    working_directory: Optional[str] = None
    chromium: bool = False
    electron: bool = False


@dataclass(frozen=True)
class AgentSpec:
    """Who drives the program: a model's backend and goal, or a scripted list of decisions."""

    goal: str
    backend: str = "scripted"
    model: Optional[str] = None
    decisions: Tuple[Dict[str, Any], ...] = ()
    max_steps: int = _DEFAULT_MAX_STEPS
    wall_seconds: float = _DEFAULT_WALL_SECONDS
    via: str = "cli"
    executable: Optional[str] = None
    timeout_s: float = _DEFAULT_CLI_TIMEOUT_S


@dataclass(frozen=True)
class RecordSpec:
    """How the window is filmed, and what the film must show."""

    fps: float = _DEFAULT_FPS
    settle_seconds: float = _DEFAULT_SETTLE_SECONDS
    min_frames: int = _DEFAULT_MIN_FRAMES
    max_blank_ratio: float = _DEFAULT_MAX_BLANK_RATIO
    min_motion: Optional[float] = None


@dataclass(frozen=True)
class CheckSpec:
    """What the finished run is held to besides its film."""

    controls_contain: Tuple[str, ...] = ()
    trajectory: Optional[Dict[str, Any]] = None
    baseline: Optional[str] = None
    compare: str = "final"
    tolerance_pct: float = _DEFAULT_TOLERANCE_PCT
    per_pixel_threshold: int = _DEFAULT_PIXEL_THRESHOLD
    masks: Tuple[Tuple[int, int, int, int], ...] = ()
    #: True: the program must have exited by the end; False: it must still run; None: not checked.
    program_exits: Optional[bool] = None
    #: Fields the state the program publishes must hold at the end, with those very values and types.
    state: Optional[Dict[str, Any]] = None


@dataclass(frozen=True)
class RegressionSpec:
    """One background regression run, read and checked from its JSON form."""

    name: str
    launch: LaunchSpec
    agent: Optional[AgentSpec] = None
    replay: Optional[str] = None
    mode: str = "hidden"
    wake_display: bool = False
    window: Optional[str] = None
    ready_seconds: float = _DEFAULT_READY_SECONDS
    record: RecordSpec = field(default_factory=RecordSpec)
    checks: CheckSpec = field(default_factory=CheckSpec)

    @property
    def file_name(self) -> str:
        """The name made safe for a file or folder name."""
        return _SAFE_NAME.sub("-", self.name).strip("-.") or "regression"


def _mapping(value: Any, what: str) -> Mapping[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise BackgroundRegressionError(f"{what} is an object, not {type(value).__name__}")
    return value


def _positive(value: Any, what: str) -> float:
    number = float(value)
    if number <= 0:
        raise BackgroundRegressionError(f"{what} must be more than 0, not {value!r}")
    return number


def _choice(value: Any, choices: Tuple[str, ...], what: str) -> str:
    text = str(value)
    if text not in choices:
        raise BackgroundRegressionError(f"{what} is one of {', '.join(choices)}, not {value!r}")
    return text


def _resolved(path: Any, base: Path) -> str:
    """A path the spec names, taken only inside the spec's folder, the working folder or the temporary folder.

    A spec can come from a file, an MCP client or an action file, and a run reads a replayed trajectory
    and writes (and clears) a baseline folder: no path in it may reach elsewhere on the disk.
    """
    # Checked as text, before anything on the disk is touched: normpath folds "..", it reads nothing.
    full = os.path.normpath(os.path.join(os.path.abspath(base), os.path.expanduser(str(path))))
    roots = (os.path.realpath(base), os.path.realpath(os.getcwd()), os.path.realpath(tempfile.gettempdir()))
    if not any(_inside(full, root) for root in roots):
        raise BackgroundRegressionError(f"{path} lies outside the spec's folder, the working folder and the "
                                        "temporary folder")
    return full


def _inside(path: str, root: str) -> bool:
    """Whether ``path`` is ``root`` or lies under it, both normalised text (a path on another drive is not)."""
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(root)]) == os.path.normcase(root)
    except ValueError:
        return False


def _launch(data: Mapping[str, Any], base: Path) -> LaunchSpec:
    argv = data.get("argv")
    if isinstance(argv, str) or not argv:
        raise BackgroundRegressionError("launch.argv is a non-empty list of strings, not one command line")
    directory = data.get("working_directory")
    return LaunchSpec(tuple(str(part) for part in argv),
                      _resolved(directory, base) if directory else None,
                      bool(data.get("chromium", False)), bool(data.get("electron", False)))


def _goal(data: Mapping[str, Any]) -> str:
    goal = data.get("goal")
    if not isinstance(goal, str) or not goal.strip():
        raise BackgroundRegressionError("agent.goal is the task the agent is given, a non-empty string")
    return goal


def _decisions(data: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    decisions = data.get("decisions") or []
    if not isinstance(decisions, list) or not all(isinstance(entry, Mapping) for entry in decisions):
        raise BackgroundRegressionError("agent.decisions is a list of {tool, input} or {stop, message} objects")
    return decisions


def _who_drives(data: Mapping[str, Any], scripted: bool) -> Tuple[str, str]:
    """The backend (scripted, or a model's family) and how a model is asked (its CLI, or its API)."""
    backend = _choice(data.get("backend", "scripted" if scripted else "anthropic"), BACKENDS, "agent.backend")
    if backend == "scripted" and not scripted:
        raise BackgroundRegressionError("a scripted agent needs its decisions")
    via = _choice(data.get("via", "cli"), VIA, "agent.via")
    if via == "api" and backend not in _API_FAMILIES:
        raise BackgroundRegressionError(f"agent.via api is for {', '.join(_API_FAMILIES)}; {backend} goes through "
                                        "its CLI")
    return backend, via


def _text_or_none(value: Any) -> Optional[str]:
    return str(value) if value else None


def _agent(data: Mapping[str, Any]) -> AgentSpec:
    goal = _goal(data)
    decisions = _decisions(data)
    backend, via = _who_drives(data, bool(decisions))
    return AgentSpec(goal, backend, _text_or_none(data.get("model")), tuple(dict(entry) for entry in decisions),
                     int(_positive(data.get("max_steps", _DEFAULT_MAX_STEPS), "agent.max_steps")),
                     _positive(data.get("wall_seconds", _DEFAULT_WALL_SECONDS), "agent.wall_seconds"),
                     via, _text_or_none(data.get("executable")),
                     _positive(data.get("timeout_s", _DEFAULT_CLI_TIMEOUT_S), "agent.timeout_s"))


def _record(data: Mapping[str, Any]) -> RecordSpec:
    ratio = float(data.get("max_blank_ratio", _DEFAULT_MAX_BLANK_RATIO))
    if not 0 <= ratio <= 1:
        raise BackgroundRegressionError(f"record.max_blank_ratio is between 0 and 1, not {ratio!r}")
    motion = data.get("min_motion")
    return RecordSpec(_positive(data.get("fps", _DEFAULT_FPS), "record.fps"),
                      max(0.0, float(data.get("settle_seconds", _DEFAULT_SETTLE_SECONDS))),
                      int(data.get("min_frames", _DEFAULT_MIN_FRAMES)), ratio,
                      None if motion is None else float(motion))


def _mask(entry: Any) -> Tuple[int, int, int, int]:
    if isinstance(entry, (str, bytes)) or len(entry) != _MASK_SIDES:
        raise BackgroundRegressionError(f"a mask is [left, top, right, bottom], not {entry!r}")
    left, top, right, bottom = (int(side) for side in entry)
    return left, top, right, bottom


def _known_rubric(rubric: Mapping[str, Any]) -> None:
    from je_auto_control.utils.trajectory_eval.trajectory_eval import RUBRIC_KEYS
    unknown = sorted(set(map(str, rubric)) - RUBRIC_KEYS)
    if unknown:
        raise BackgroundRegressionError(f"checks.trajectory has unknown keys {unknown}; "
                                        f"it takes some of {sorted(RUBRIC_KEYS)}")


def _program_exits(value: Any) -> Optional[bool]:
    if value is None or isinstance(value, bool):
        return value
    raise BackgroundRegressionError("checks.program_exits is true (the program must have exited by the end) or "
                                    f"false (it must still run), not {value!r}")


def _state(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return None
    from je_auto_control.utils.state_page.publisher import check_fields
    fields = dict(_mapping(value, "checks.state"))
    if not fields:
        raise BackgroundRegressionError("checks.state names at least one field and the value it must hold")
    try:
        check_fields(fields)
    except ValueError as error:
        raise BackgroundRegressionError(f"checks.state: {error}") from error
    return fields


def _checks(data: Mapping[str, Any], base: Path) -> CheckSpec:
    contain = data.get("controls_contain") or []
    if isinstance(contain, str):
        contain = [contain]
    rubric = data.get("trajectory")
    if rubric:
        _known_rubric(_mapping(rubric, "checks.trajectory"))
    baseline = data.get("baseline")
    return CheckSpec(tuple(str(text) for text in contain),
                     dict(_mapping(rubric, "checks.trajectory")) if rubric else None,
                     _resolved(baseline, base) if baseline else None,
                     _choice(data.get("compare", "final"), COMPARE_WHAT, "checks.compare"),
                     max(0.0, float(data.get("tolerance_pct", _DEFAULT_TOLERANCE_PCT))),
                     int(data.get("per_pixel_threshold", _DEFAULT_PIXEL_THRESHOLD)),
                     tuple(_mask(entry) for entry in data.get("masks") or []),
                     _program_exits(data.get("program_exits")), _state(data.get("state")))


def _driver(data: Mapping[str, Any], base: Path) -> Tuple[Optional[AgentSpec], Optional[str]]:
    agent, replay = data.get("agent"), data.get("replay")
    if (agent is None) == (replay is None):
        raise BackgroundRegressionError("a spec has either an agent (who drives the program) or a replay "
                                        "(a trajectory an earlier run wrote), and not both")
    if agent is not None:
        return _agent(_mapping(agent, "agent")), None
    return None, _resolved(replay, base)


def spec_from_mapping(data: Mapping[str, Any], base_directory: Optional[str] = None) -> RegressionSpec:
    """A :class:`RegressionSpec` from its JSON form; relative paths are read against ``base_directory``."""
    data = _mapping(data, "a regression spec")
    base = Path(base_directory or os.getcwd())
    name = str(data.get("name") or "regression")
    agent, replay = _driver(data, base)
    window = data.get("window")
    return RegressionSpec(
        name=name, launch=_launch(_mapping(data.get("launch"), "launch"), base), agent=agent, replay=replay,
        mode=_choice(data.get("mode", "hidden"), _MODES, "mode"), wake_display=bool(data.get("wake_display")),
        window=str(window) if window else None,
        ready_seconds=_positive(data.get("ready_seconds", _DEFAULT_READY_SECONDS), "ready_seconds"),
        record=_record(_mapping(data.get("record"), "record")),
        checks=_checks(_mapping(data.get("checks"), "checks"), base))


def load_spec(spec: Any) -> RegressionSpec:
    """A spec from a :class:`RegressionSpec`, a JSON object, or the path of a JSON file holding one."""
    if isinstance(spec, RegressionSpec):
        return spec
    if isinstance(spec, Mapping):
        return spec_from_mapping(spec)
    path = Path(os.path.expanduser(os.fspath(spec)))
    if not path.is_file():
        raise BackgroundRegressionError(f"no regression spec at {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise BackgroundRegressionError(f"{path} is not JSON: {error}") from error
    return spec_from_mapping(data, str(path.resolve().parent))
