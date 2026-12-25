"""The named steps of a ``background_desktop`` profile: what to send, when, and what the program then says.

A program that publishes its state (:mod:`je_auto_control.utils.state_page`) can be driven by steps instead
of single inputs. The profile names the state's schema and the fields that may be read, and for each step
the state it needs (``when``), the inputs it sends (``do``) and the state it must lead to (``until``)::

    "state": {"schema": "my-editor", "version": 1, "fields": ["screen", "saved", "text"]},
    "steps": {
      "write": {"inputs": ["line"], "when": {"screen": "editor"},
                "do": [{"tool": "AC_background_desktop_type", "arguments": {"text": {"input": "line"}}}],
                "until": {"text": {"input": "line"}}}}

A program that also reads a control page (:mod:`je_auto_control.utils.state_page.subscriber`) can be told what
to do instead: ``control`` repeats what the program lets its host write, and a step has ``write``, one command,
in place of ``do``::

    "control": {"schema": "my-editor-control", "version": 1, "fields": {"zoom": {"type": "int", "min": 10}}},
    "steps": {"zoom": {"inputs": ["percent"], "write": {"zoom": {"input": "percent"}},
                       "until": {"zoom": {"input": "percent"}}}}

A task gives a step's name and its inputs, and nothing else reaches the program. An input is text, or what the
control field it fills takes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import re
from typing import Any, Mapping

from je_auto_control.utils.agent_runtime.errors import AgentTaskError
from je_auto_control.utils.agent_runtime.models import detached
from je_auto_control.utils.agent_runtime.semantic_snapshot import _fields
from je_auto_control.utils.background_desktop._states import holds
from je_auto_control.utils.state_page.publisher import checked_schema
from je_auto_control.utils.state_page.subscriber import ControlSpec

#: The one tool of a task whose program publishes its state.
STEP_TOOL = "AC_background_desktop_step"
DEFAULT_STEP_S = 10.0
MAX_STEP_S = 300.0
MAX_STEPS = 32
_MAX_ACTIONS = 16
_MAX_INPUTS = 8
_MAX_INPUT_TEXT = 8000
_STATE_KEYS = frozenset({"schema", "version", "fields"})
_STEP_KEYS = frozenset({"inputs", "when", "do", "write", "until", "timeout"})
#: The JSON type of an input, by the type of the control field it fills.
_INPUT_TYPES = {"text": "string", "int": "integer", "bool": "boolean"}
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
    """One step with a task's inputs put in: ready to be sent, once. It has ``actions`` or a command to ``write``."""

    name: str
    when: dict[str, Any]
    actions: tuple[tuple[str, dict[str, Any]], ...]
    until: dict[str, Any]
    timeout: float
    write: dict[str, Any] = field(default_factory=dict)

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
    """Check a profile's ``state`` and ``steps``, which come together or not at all, and the ``control`` for them."""
    if not {"state", "steps", "control"} & set(data):
        return {}
    if "state" not in data or "steps" not in data:
        raise AgentTaskError("background desktop state and steps are given together, and control only with them")
    state = _state(data["state"])
    control = _control(data["control"]) if "control" in data else None
    steps = data["steps"]
    if not isinstance(steps, dict) or not 1 <= len(steps) <= MAX_STEPS:
        raise AgentTaskError(f"background desktop steps are 1 to {MAX_STEPS} named steps")
    settings = {"state": state, "steps": {_named(name): _step(name, step, frozenset(state["fields"]), control)
                                          for name, step in steps.items()}}
    return settings if control is None else {**settings, "control": control}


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


def _control(value: Any) -> dict[str, Any]:
    """What the program lets its host write, as its own control spec says it."""
    if not isinstance(value, dict) or set(value) != _STATE_KEYS:
        raise AgentTaskError("background desktop control holds schema, version and fields")
    try:
        checked_schema(value["schema"], value["version"])
        fields = ControlSpec(value["fields"]).fields
    except ValueError as error:
        raise AgentTaskError(f"background desktop control: {error}") from error
    return {"schema": value["schema"], "version": value["version"], "fields": fields}


def _step(name: str, value: Any, readable: frozenset[str], control: Mapping[str, Any] | None) -> dict[str, Any]:
    if (not isinstance(value, dict) or set(value) - _STEP_KEYS or "until" not in value
            or ("do" in value) == ("write" in value)):
        raise AgentTaskError(f"step {name!r} holds until and one of do or write, and optionally inputs, when and "
                             "timeout")
    acts = "do" if "do" in value else "write"
    step = {"inputs": _input_names(name, value.get("inputs", [])), "when": value.get("when", {}), acts: value[acts],
            "until": value["until"], "timeout": _seconds(name, value.get("timeout", DEFAULT_STEP_S))}
    if acts == "do":
        _check_sends(name, step["do"])
    else:
        _check_write(name, step["write"], control)
    if step["when"] != {}:
        _check_condition(name, step["when"], readable)
    _check_condition(name, step["until"], readable)
    if _used([step["when"], step[acts], step["until"]]) != set(step["inputs"]):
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


def _check_write(name: str, fields: Any, control: Mapping[str, Any] | None) -> None:
    if control is None:
        raise AgentTaskError(f"step {name!r} writes a command, and the profile has no control that allows any")
    if not isinstance(fields, dict) or not fields:
        raise AgentTaskError(f"step {name!r} writes one or more fields of the profile's control")
    filled: dict[str, str] = {}
    for key, value in fields.items():
        used = _input(value)
        if not used or key not in control["fields"]:
            _check_command(name, {key: value}, control)
        elif filled.setdefault(used, control["fields"][key]["type"]) != control["fields"][key]["type"]:
            raise AgentTaskError(f"step {name!r} gives input {used!r} to fields of different types")


def _check_command(name: str, fields: Mapping[str, Any], control: Mapping[str, Any]) -> None:
    """Refuse what the program would drop: it would act on the rest, and nobody asked for that."""
    rejected = ControlSpec(control["fields"]).check(fields)[1]
    if rejected:
        raise AgentTaskError(f"step {name!r} writes what the program does not allow: {_shown(rejected)}")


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


def _filled(value: Any, inputs: Mapping[str, Any]) -> Any:
    name = _input(value)
    if name:
        return inputs[name]
    if isinstance(value, dict):
        return {key: _filled(item, inputs) for key, item in value.items()}
    return [_filled(item, inputs) for item in value] if isinstance(value, list) else value


def _input_rules(step: Mapping[str, Any], control: Mapping[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    """The rules of the control fields each input of a step fills; none for one that is only text to send."""
    rules: dict[str, list[dict[str, Any]]] = {name: [] for name in step["inputs"]}
    for key, value in step.get("write", {}).items():
        if control is not None and _input(value):
            rules[_input(value)].append(control["fields"][key])
    return rules


def _kind(rules: list[dict[str, Any]]) -> str:
    return rules[0]["type"] if rules else "text"


def _given(name: str, kinds: Mapping[str, str], inputs: Any) -> dict[str, Any]:
    if not isinstance(inputs, dict) or set(inputs) != set(kinds):
        raise AgentTaskError(f"step {name!r} takes the inputs {list(kinds)}")
    for given, value in inputs.items():
        _check_input(name, given, kinds[given], value)
    return inputs


def _check_input(name: str, given: str, kind: str, value: Any) -> None:
    if kind == "text":
        if not isinstance(value, str) or len(value) > _MAX_INPUT_TEXT or "\x00" in value:
            raise AgentTaskError(f"input {given!r} of step {name!r} is text of at most {_MAX_INPUT_TEXT} characters")
    elif type(value) is not (int if kind == "int" else bool):
        wanted = "a whole number" if kind == "int" else "true or false"
        raise AgentTaskError(f"input {given!r} of step {name!r} is {wanted}")


def bind_step(steps: Mapping[str, Any], arguments: Mapping[str, Any],
              control: Mapping[str, Any] | None = None) -> BoundStep:
    """The step a task asked for, with its inputs in place; anything else in the call is refused.

    ``control`` is the profile's, for steps that write: a command the program would not take whole is refused.
    """
    if not isinstance(arguments, Mapping) or set(arguments) - {"step", "inputs"} or "step" not in arguments:
        raise AgentTaskError(f"{STEP_TOOL} takes a step and its inputs")
    name = arguments["step"]
    if not isinstance(name, str) or name not in steps:
        raise AgentTaskError(f"the profile has no such step; it has {', '.join(sorted(steps))}")
    step = detached(steps[name])
    kinds = {used: _kind(rules) for used, rules in _input_rules(step, control).items()}
    given = _given(name, kinds, detached(arguments.get("inputs", {})))
    write = _filled(step.get("write", {}), given)
    if write:
        if control is None:
            raise AgentTaskError(f"step {name!r} writes a command, and the profile has no control that allows any")
        _check_command(name, write, control)
    return BoundStep(name, _filled(step["when"], given),
                     tuple((action["tool"], _filled(action["arguments"], given)) for action in step.get("do", ())),
                     _filled(step["until"], given), float(step["timeout"]), write)


def _described(name: str, rules: list[dict[str, Any]]) -> str:
    """An input as a model is told of it, with what the control fields it fills allow."""
    return f"{name} {' and '.join(_shown(rule) for rule in rules)}" if rules else name


def step_tool(steps: Mapping[str, Any], control: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The step tool as a model is offered it: which steps there are, what each needs and leads to."""
    lines, kinds, allowed = [], {"text"}, detached(control)
    for name, step in sorted(detached(steps).items()):
        rules = _input_rules(step, allowed)
        kinds.update(_kind(item) for item in rules.values())
        needs = f"needs {_shown(step['when'])}, " if step["when"] else ""
        takes = f"takes inputs {', '.join(_described(*item) for item in rules.items())}, " if rules else ""
        lines.append(f"- {name}: {needs}{takes}leads to {_shown(step['until'])}")
    types = [_INPUT_TYPES[kind] for kind in _INPUT_TYPES if kind in kinds]
    return {"type": "function", "function": {
        "name": STEP_TOOL,
        "description": "Run one reviewed step in the program and wait for the state it leads to.\n" + "\n".join(lines),
        "parameters": {"type": "object", "additionalProperties": False, "required": ["step"], "properties": {
            "step": {"type": "string", "enum": sorted(steps)},
            "inputs": {"type": "object",
                       "additionalProperties": {"type": types if len(types) > 1 else types[0]}}}}}}


__all__ = ["BoundStep", "STEP_TOOL", "bind_step", "state_settings", "step_tool"]
