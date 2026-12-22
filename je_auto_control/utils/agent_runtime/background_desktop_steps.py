"""The named steps of a ``background_desktop`` profile: what to send, when, and what the program then says.

A program that publishes its state (:mod:`je_auto_control.utils.state_page`) can be driven by steps instead
of single inputs. The profile names the state's schema and the fields that may be read, and for each step
the state it needs (``when``), the inputs it sends (``do``) and the state it must lead to (``until``)::

    "state": {"schema": "my-editor", "version": 1, "fields": ["screen", "saved", "text"]},
    "steps": {
      "write": {"inputs": ["line"], "when": {"screen": "editor"},
                "do": [{"tool": "AC_background_desktop_type", "arguments": {"text": {"input": "line"}}}],
                "until": {"text": {"input": "line"}}}}

A task gives a step's name and its inputs, and nothing else reaches the program.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
from typing import Any, Mapping

from je_auto_control.utils.agent_runtime.errors import AgentTaskError
from je_auto_control.utils.agent_runtime.models import detached
from je_auto_control.utils.agent_runtime.semantic_snapshot import _fields
from je_auto_control.utils.background_desktop._states import holds
from je_auto_control.utils.state_page.publisher import checked_schema

#: The one tool of a task whose program publishes its state.
STEP_TOOL = "AC_background_desktop_step"
DEFAULT_STEP_S = 10.0
MAX_STEP_S = 300.0
MAX_STEPS = 32
_MAX_ACTIONS = 16
_MAX_INPUTS = 8
_MAX_INPUT_TEXT = 8000
_STATE_KEYS = frozenset({"schema", "version", "fields"})
_STEP_KEYS = frozenset({"inputs", "when", "do", "until", "timeout"})
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
#: What a step may send, with the arguments each tool needs and those it may be given.
_SENDS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "AC_background_desktop_type": (frozenset({"text"}), frozenset({"window"})),
    "AC_background_desktop_key": (frozenset({"key"}), frozenset({"window"})),
    "AC_background_desktop_paste": (frozenset({"text"}), frozenset({"window", "key", "timeout"})),
    "AC_background_desktop_click": (frozenset({"x", "y"}), frozenset({"window", "button", "double"})),
    "AC_background_desktop_set_text": (frozenset({"x", "y", "text"}), frozenset({"window"})),
    "AC_background_desktop_invoke": (frozenset({"x", "y"}), frozenset({"window"})),
    "AC_background_desktop_wait": (frozenset(), frozenset({"window", "gone", "control_text", "timeout"})),
}


@dataclass(frozen=True)
class BoundStep:
    """One step with a task's inputs put in: ready to be sent, once."""

    name: str
    when: dict[str, Any]
    actions: tuple[tuple[str, dict[str, Any]], ...]
    until: dict[str, Any]
    timeout: float

    def review(self, fields: Mapping[str, Any]) -> None:
        """Refuse the step where the program's state does not call for it; nothing has been sent then."""
        if not holds(fields, self.when):
            now = {name: fields.get(name) for name in self.when}
            raise AgentTaskError(f"step {self.name!r} needs {_shown(self.when)}; the program is at {_shown(now)}")
        if holds(fields, self.until):
            # the program would have nothing new to say, so no answer could tell whether it handled the step
            raise AgentTaskError(f"step {self.name!r} is not needed: the program already says {_shown(self.until)}")


def _shown(fields: Mapping[str, Any]) -> str:
    return json.dumps(dict(fields), ensure_ascii=False, sort_keys=True)[:500]


# --- reading a profile --------------------------------------------------------

def state_settings(data: Mapping[str, Any]) -> dict[str, Any]:
    """Check a profile's ``state`` and ``steps``, which come together or not at all."""
    if "state" not in data and "steps" not in data:
        return {}
    if "state" not in data or "steps" not in data:
        raise AgentTaskError("background desktop state and steps are given together")
    state = _state(data["state"])
    steps = data["steps"]
    if not isinstance(steps, dict) or not 1 <= len(steps) <= MAX_STEPS:
        raise AgentTaskError(f"background desktop steps are 1 to {MAX_STEPS} named steps")
    return {"state": state, "steps": {_named(name): _step(name, step, frozenset(state["fields"]))
                                      for name, step in steps.items()}}


def _named(name: Any) -> str:
    if not isinstance(name, str) or _NAME.fullmatch(name) is None:
        raise AgentTaskError("a step or input name is 1-64 letters, digits, '_' or '-', a letter first")
    return name


def _state(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != _STATE_KEYS:
        raise AgentTaskError("background desktop state holds schema, version and fields")
    try:
        checked_schema(value["schema"], value["version"])
    except ValueError as error:
        raise AgentTaskError(str(error)) from error
    names = value["fields"]
    if not isinstance(names, list) or len(set(map(str, names))) != len(names):
        raise AgentTaskError("background desktop state fields are a list of different names")
    _fields(dict.fromkeys(names, None))
    return {"schema": value["schema"], "version": value["version"], "fields": sorted(names)}


def _step(name: str, value: Any, readable: frozenset[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) - _STEP_KEYS or not {"do", "until"} <= set(value):
        raise AgentTaskError(f"step {name!r} holds do and until, and optionally inputs, when and timeout")
    step = {"inputs": _input_names(name, value.get("inputs", [])), "when": value.get("when", {}), "do": value["do"],
            "until": value["until"], "timeout": _seconds(name, value.get("timeout", DEFAULT_STEP_S))}
    _check_sends(name, step["do"])
    if step["when"] != {}:
        _check_condition(name, step["when"], readable)
    _check_condition(name, step["until"], readable)
    if _used([step["when"], step["do"], step["until"]]) != set(step["inputs"]):
        raise AgentTaskError(f"step {name!r} must use the inputs it names, and no others")
    return step


def _input_names(name: str, value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > _MAX_INPUTS or len(set(map(str, value))) != len(value):
        raise AgentTaskError(f"step {name!r} takes at most {_MAX_INPUTS} different inputs")
    return [_named(item) for item in value]


def _seconds(name: str, value: Any) -> float:
    if (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
            or not 0 < value <= MAX_STEP_S):
        raise AgentTaskError(f"step {name!r} waits over 0 and at most {MAX_STEP_S:g} seconds")
    return float(value)


def _check_sends(name: str, actions: Any) -> None:
    if not isinstance(actions, list) or not 1 <= len(actions) <= _MAX_ACTIONS:
        raise AgentTaskError(f"step {name!r} sends 1 to {_MAX_ACTIONS} inputs to the program")
    for action in actions:
        _check_send(name, action)


def _check_send(name: str, action: Any) -> None:
    if not isinstance(action, dict) or set(action) != {"tool", "arguments"} or action["tool"] not in _SENDS:
        raise AgentTaskError(f"step {name!r} sends {{tool, arguments}} objects with one of {', '.join(_SENDS)}")
    needed, optional = _SENDS[action["tool"]]
    given = action["arguments"]
    if not isinstance(given, dict) or not needed <= set(given) <= needed | optional:
        raise AgentTaskError(f"step {name!r}: {action['tool']} takes {', '.join(sorted(needed | optional))}")


def _check_condition(name: str, fields: Any, readable: frozenset[str]) -> None:
    if not isinstance(fields, dict) or not fields or not set(fields) <= readable:
        raise AgentTaskError(f"step {name!r} compares fields of the profile's state only")
    _fields({key: None if _input(value) else value for key, value in fields.items()})


# --- a task's inputs ----------------------------------------------------------

def _input(value: Any) -> str:
    """The name of the input a value stands for, or nothing."""
    if isinstance(value, dict) and set(value) == {"input"}:
        return _named(value["input"])
    return ""


def _used(value: Any) -> set[str]:
    name = _input(value)
    if name:
        return {name}
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return set().union(*(_used(item) for item in items)) if items else set()


def _filled(value: Any, inputs: Mapping[str, str]) -> Any:
    name = _input(value)
    if name:
        return inputs[name]
    if isinstance(value, dict):
        return {key: _filled(item, inputs) for key, item in value.items()}
    return [_filled(item, inputs) for item in value] if isinstance(value, list) else value


def _given(name: str, wanted: list[str], inputs: Any) -> dict[str, str]:
    if not isinstance(inputs, dict) or set(inputs) != set(wanted):
        raise AgentTaskError(f"step {name!r} takes the inputs {wanted}")
    if not all(isinstance(text, str) and len(text) <= _MAX_INPUT_TEXT and "\x00" not in text
               for text in inputs.values()):
        raise AgentTaskError(f"the inputs of step {name!r} are text of at most {_MAX_INPUT_TEXT} characters")
    return inputs


def bind_step(steps: Mapping[str, Any], arguments: Mapping[str, Any]) -> BoundStep:
    """The step a task asked for, with its inputs in place; anything else in the call is refused."""
    if not isinstance(arguments, Mapping) or set(arguments) - {"step", "inputs"} or "step" not in arguments:
        raise AgentTaskError(f"{STEP_TOOL} takes a step and its inputs")
    name = arguments["step"]
    if not isinstance(name, str) or name not in steps:
        raise AgentTaskError(f"the profile has no such step; it has {', '.join(sorted(steps))}")
    step = detached(steps[name])
    given = _given(name, step["inputs"], detached(arguments.get("inputs", {})))
    return BoundStep(name, _filled(step["when"], given),
                     tuple((action["tool"], _filled(action["arguments"], given)) for action in step["do"]),
                     _filled(step["until"], given), float(step["timeout"]))


def step_tool(steps: Mapping[str, Any]) -> dict[str, Any]:
    """The step tool as a model is offered it: which steps there are, what each needs and leads to."""
    lines = []
    for name, step in sorted(detached(steps).items()):
        needs = f"needs {_shown(step['when'])}, " if step["when"] else ""
        takes = f"takes inputs {', '.join(step['inputs'])}, " if step["inputs"] else ""
        lines.append(f"- {name}: {needs}{takes}leads to {_shown(step['until'])}")
    return {"type": "function", "function": {
        "name": STEP_TOOL,
        "description": "Run one reviewed step in the program and wait for the state it leads to.\n" + "\n".join(lines),
        "parameters": {"type": "object", "additionalProperties": False, "required": ["step"], "properties": {
            "step": {"type": "string", "enum": sorted(steps)},
            "inputs": {"type": "object", "additionalProperties": {"type": "string"}}}}}}


__all__ = ["BoundStep", "STEP_TOOL", "bind_step", "state_settings", "step_tool"]
