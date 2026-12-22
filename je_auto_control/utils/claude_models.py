"""What the Claude models differ in, read from a model id.

Shared by everything here that calls Claude: the agent backends, the planner
and the vision locator. It imports nothing, so each of them can use it before
the ``anthropic`` SDK is known to be installed.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

COMPUTER_TOOLSET = "computer_toolset_20260801"
COMPUTER_BETA_TOOL = "computer_20251124"
COMPUTER_FIRST_TOOL = "computer_20250124"

#: The model computer use runs on unless told otherwise.
COMPUTER_USE_MODEL = "claude-opus-5"

#: Output tokens one reply may use. Claude 5 and later think before they
#: answer unless told otherwise, and the thinking counts: a limit sized for the
#: answer alone (64 for a pair of coordinates, 1024 for one tool call) ran out
#: before the answer began. It is a ceiling; only tokens written are billed.
MAX_REPLY_TOKENS = 8192

#: ``stop_reason`` of a reply that is not a whole answer. None of its tool
#: calls may run: one cut short can be a click without its coordinates.
INCOMPLETE_STOP_REASONS = frozenset({
    "max_tokens", "model_context_window_exceeded", "refusal", "schema_enforcement_failed",
})

#: "claude-<family>-<major>[-<minor>]", minor being one or two digits (a date
#: suffix is eight), anywhere in the id so Bedrock / Vertex ids match too.
_MODEL_VERSION = re.compile(
    r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?![0-9])")  # NOSONAR python:S6353  # reason: \d also matches Unicode digits


def model_version(model: Optional[str]) -> Optional[Tuple[str, Tuple[int, int]]]:
    """``("opus", (5, 6))`` for ``claude-opus-5-6``; ``None`` for an id this cannot read."""
    match = _MODEL_VERSION.search(model or "")
    if match is None:
        return None
    return match.group(1), (int(match.group(2)), int(match.group(3) or 0))


def computer_tool_type(model: Optional[str]) -> str:
    """The computer-use tool version to send ``model``; it refuses the others with a 400.

    Fable 5.2, the 5.5 models and everything later take the toolset. Before
    them ``computer_20251124`` goes back to Opus 4.5 and the 4.6 models, and
    the models older than those take ``computer_20250124``. An id this cannot
    read, such as a deployment name, gets ``computer_20251124``.
    """
    known = model_version(model)
    if known is None:
        return COMPUTER_BETA_TOOL
    family, version = known
    if version >= (5, 2):
        return COMPUTER_TOOLSET
    if version >= (4, 6) or (family == "opus" and version == (4, 5)):
        return COMPUTER_BETA_TOOL
    return COMPUTER_FIRST_TOOL


def incomplete_reason(response: object) -> Optional[str]:
    """Why ``response`` is not a whole answer, or ``None`` when it is one."""
    reason = response.get("stop_reason") if isinstance(response, dict) else getattr(response, "stop_reason", None)
    return reason if isinstance(reason, str) and reason in INCOMPLETE_STOP_REASONS else None


__all__ = [
    "COMPUTER_BETA_TOOL", "COMPUTER_FIRST_TOOL", "COMPUTER_TOOLSET", "COMPUTER_USE_MODEL",
    "INCOMPLETE_STOP_REASONS", "MAX_REPLY_TOKENS",
    "computer_tool_type", "incomplete_reason", "model_version",
]
