"""What a ``background_desktop`` target profile holds: the one program its tasks drive, and how it starts.

A profile is written by whoever manages the host. A task on it opens a hidden desktop of its own, where
this program and nothing else is started, and drives it with the window tools below, or, if the program
publishes its state, with the steps the profile names (:mod:`.background_desktop_steps`). Neither the task nor
a model can name another program, desktop or process, nor what of its memory is read: a ``probe`` says that.
"""
from __future__ import annotations

import math
import os
from typing import Any, Iterable, Mapping

from je_auto_control.utils.agent_runtime.background_desktop_steps import STEP_TOOL, state_settings
from je_auto_control.utils.agent_runtime.errors import AgentTaskError
from je_auto_control.utils.background_desktop.window_tools import WAIT_TOOL, WINDOW_TOOLS
from je_auto_control.utils.process_memory.located_probe import ProgramProbe, ProgramProbeError, parse_program_probe

#: What a managed task may do to the program on its background desktop.
BACKGROUND_DESKTOP_TOOLS = frozenset((*WINDOW_TOOLS, WAIT_TOOL))
#: How long the program's window is waited for, and the most a profile may ask.
DEFAULT_START_S = 20.0
MAX_START_S = 300.0
_MAX_ARGUMENTS = 64
_MAX_TEXT = 4096
_FIELDS = frozenset({"program", "working_directory", "window", "start_seconds", "chromium", "electron",
                     "state", "steps", "control", "probe"})
#: What the fields a profile's probe finds are called.
_PROBE_NAME = "program"


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value or len(value) > _MAX_TEXT or "\x00" in value:
        raise AgentTaskError(f"background desktop {name} must be nonempty bounded text")
    return value


def _program(value: Any) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= _MAX_ARGUMENTS:
        raise AgentTaskError("background desktop profiles name their program as a list: its path, then its arguments")
    if not all(isinstance(part, str) and len(part) <= _MAX_TEXT and "\x00" not in part for part in value):
        raise AgentTaskError("background desktop program arguments must be bounded text")
    if not os.path.isabs(_text(value[0], "program")):
        raise AgentTaskError("background desktop program must be an absolute path")
    return list(value)


def _seconds(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise AgentTaskError("background desktop start_seconds must be a number")
    if not 0 < value <= MAX_START_S:
        raise AgentTaskError(f"background desktop start_seconds must be over 0 and at most {MAX_START_S:g}")
    return float(value)


def _drivers(data: dict[str, Any]) -> dict[str, bool]:
    chosen = {name: data.get(name, False) for name in ("chromium", "electron")}
    if not all(isinstance(value, bool) for value in chosen.values()):
        raise AgentTaskError("background desktop chromium and electron must be true or false")
    if all(chosen.values()):
        raise AgentTaskError("a background desktop program is a Chromium browser or an Electron app, not both")
    return chosen


def profile_probe(settings: Mapping[str, Any]) -> ProgramProbe | None:
    """The probe a profile describes, if it does."""
    if "probe" not in settings:
        return None
    try:
        return parse_program_probe(_PROBE_NAME, settings["probe"])
    except ProgramProbeError as error:
        raise AgentTaskError(f"background desktop probe: {error}") from error


def _probed(data: dict[str, Any]) -> dict[str, Any]:
    """The probe as the profile gives it, checked: for a program that publishes no state."""
    if profile_probe(data) is None:
        return {}
    if "state" in data:
        raise AgentTaskError("a background desktop program publishes its state or is read by a probe, not both")
    return {"probe": data["probe"]}


def background_desktop_settings(data: dict[str, Any]) -> dict[str, Any]:
    """Check a profile's settings and fill in what it leaves out; nothing is looked up or started."""
    if set(data) - _FIELDS or "program" not in data:
        raise AgentTaskError("background desktop settings hold a program and optional "
                             "working_directory, window, start_seconds, chromium, electron, probe, "
                             "or state with steps and what they may write, control")
    settings: dict[str, Any] = {"program": _program(data["program"]),
                                "start_seconds": _seconds(data.get("start_seconds", DEFAULT_START_S)),
                                **_drivers(data), **state_settings(data), **_probed(data)}
    if "window" in data:
        settings["window"] = _text(data["window"], "window")
    if "working_directory" in data:
        folder = _text(data["working_directory"], "working_directory")
        if not os.path.isabs(folder):
            raise AgentTaskError("background desktop working_directory must be an absolute path")
        settings["working_directory"] = folder
    return settings


def check_granted_tools(tools: Iterable[str], settings: Mapping[str, Any]) -> None:
    """A profile grants window tools, or steps to a program that publishes its state; never a way round them."""
    if "state" in settings:
        if set(tools) != {STEP_TOOL}:
            raise AgentTaskError(f"a background desktop profile with a state grants {STEP_TOOL} and nothing else")
    elif STEP_TOOL in set(tools):
        raise AgentTaskError(f"{STEP_TOOL} requires a profile with a state and steps")


__all__ = ["BACKGROUND_DESKTOP_TOOLS", "DEFAULT_START_S", "MAX_START_S", "background_desktop_settings",
           "check_granted_tools", "profile_probe"]
