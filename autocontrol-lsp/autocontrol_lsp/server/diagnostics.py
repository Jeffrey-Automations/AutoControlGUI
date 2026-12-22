"""Build LSP ``Diagnostic`` lists for an AutoControl action JSON file.

Two layers of checking:

1. **JSON parse**: a parse failure surfaces as a diagnostic at the
   reported error line, with severity ``Error``;
2. **Schema**: top-level must be a list (or the executor's
   ``{"auto_control": [...]}`` wrapper); each entry must be a 1- or
   2-element list ``[name]`` / ``[name, params]`` where ``name`` is a
   command the executor knows. ``params`` follows the executor's own
   dispatch rule: keyword arguments as an object or positional
   arguments as a list, except that a flow-control block command
   (``AC_loop``, ``AC_sleep`` ...) takes an object only.

A schema problem is marked on the action it is about. Diagnostics are
returned in the LSP wire shape — the server hands
them straight to ``textDocument/publishDiagnostics``.
"""
from __future__ import annotations

import json
import re
from typing import AbstractSet, Any, Dict, List, Optional, Tuple

from autocontrol_lsp.server.commands import (
    block_command_names, known_action_names,
)
from autocontrol_lsp.server.documents import range_of


_SEVERITY_ERROR = 1
_SEVERITY_WARNING = 2
_DECODER = json.JSONDecoder()
_SPACE = re.compile(r"[ \t\r\n]*")


def diagnostics_for(text: str) -> List[Dict[str, Any]]:
    """Return every problem found in ``text`` as an LSP Diagnostic dict."""
    try:
        data = json.loads(text or "")
    except json.JSONDecodeError as error:
        return [_problem(text, (error.pos, error.pos + 1), _SEVERITY_ERROR, f"invalid JSON: {error.msg}")]
    except RecursionError:
        return [_problem(text, (0, 1), _SEVERITY_ERROR, "invalid JSON: nested too deeply")]
    return _schema_diagnostics(text, data)


def _problem(text: str, span: Tuple[int, int], severity: int, message: str) -> Dict[str, Any]:
    return {"range": range_of(text, *span), "severity": severity,
            "source": "autocontrol-lsp", "message": message}


def _schema_diagnostics(text: str, data: Any) -> List[Dict[str, Any]]:
    actions = _unwrap(data)
    if actions is None:
        return [_problem(text, (0, 1), _SEVERITY_ERROR,
                         "action file must be a JSON list of [name, params] entries")]
    known = set(known_action_names())
    blocks = block_command_names()
    problems = [(index, _check_entry(entry, known, blocks)) for index, entry in enumerate(actions)]
    if not any(problem for _index, problem in problems):
        return []
    spans = _entry_spans(text)
    return [_problem(text, spans[index], _SEVERITY_WARNING, f"action[{index}]: {problem}")
            for index, problem in problems if problem]


def _entry_spans(text: str) -> List[Tuple[int, int]]:
    """Where each action of a file that parsed starts and ends in ``text``."""
    at = _skip_space(text, 0)
    if text[at] == "{":
        at = _wrapped_list_at(text, at)
    spans = []
    at = _skip_space(text, at + 1)
    while text[at] != "]":
        end = _DECODER.raw_decode(text, at)[1]
        spans.append((at, end))
        at = _next_item(text, end)
    return spans


def _wrapped_list_at(text: str, at: int) -> int:
    """Index of the value of ``auto_control`` in the object at ``at``; the last one counts."""
    found = at
    at = _skip_space(text, at + 1)
    while text[at] != "}":
        key, end = _DECODER.raw_decode(text, at)
        at = _skip_space(text, _skip_space(text, end) + 1)
        if key == "auto_control":
            found = at
        at = _next_item(text, _DECODER.raw_decode(text, at)[1])
    return found


def _next_item(text: str, end: int) -> int:
    """Index of the item after the one that ended at ``end``, or of the closing bracket."""
    at = _skip_space(text, end)
    return _skip_space(text, at + 1) if text[at] == "," else at


def _skip_space(text: str, at: int) -> int:
    space = _SPACE.match(text, at)
    return space.end() if space else at


def _unwrap(data: Any) -> Optional[List[Any]]:
    """The action list, bare or in the executor's ``auto_control`` wrapper."""
    if isinstance(data, dict):
        data = data.get("auto_control")
    return data if isinstance(data, list) else None


def _check_entry(entry: Any, known: AbstractSet[str],
                 blocks: AbstractSet[str]) -> Optional[str]:
    if not isinstance(entry, list):
        return "action must be a list of [name] or [name, params]"
    if not entry:
        return "action list cannot be empty"
    problem = _check_name(entry[0], known)
    if problem is not None:
        return problem
    if len(entry) > 2:
        return "action accepts at most [name, params]"
    if len(entry) == 2:
        return _check_params(entry[0], entry[1], blocks)
    return None


def _check_name(name: Any, known: AbstractSet[str]) -> Optional[str]:
    if not isinstance(name, str):
        return f"action name must be a string, got {type(name).__name__}"
    if not name.startswith("AC_"):
        return f"action name {name!r} must start with AC_"
    if name not in known:
        return f"unknown AC_ command: {name!r}"
    return None


def _check_params(name: str, params: Any,
                  blocks: AbstractSet[str]) -> Optional[str]:
    """The executor's rule: ``event(**params)`` or ``event(*params)``."""
    if name in blocks:
        if isinstance(params, dict):
            return None
        return f"params of flow command {name} must be an object"
    if isinstance(params, (dict, list)):
        return None
    return "params must be an object (keyword arguments) or a list (positional)"


__all__ = ["diagnostics_for"]
