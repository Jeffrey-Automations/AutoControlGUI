"""Agent backends that ask a model through its own command-line tool in print mode, not through its API.

Each turn runs the model's CLI once, non-interactively, with the goal, the
tools it may call, the steps taken so far and the latest picture attached as
an image the model reads:

* ``claude``: Claude Code, ``claude -p`` with the picture as an image block
  of a ``stream-json`` message on stdin; no built-in tools and no MCP servers,
  so the model only answers;
* ``codex``: ``codex exec --image <file>`` in a read-only sandbox, the prompt
  on stdin and the answer read from ``--output-last-message``;
* ``agy``: Google Antigravity's CLI, ``agy -p`` with the prompt as a
  ``stream-json`` text message on stdin (its stream takes no image block), the
  picture a file in its working folder it is told to open with its own file
  viewer, in ``plan`` mode with its commands, file writes, MCP servers and web
  reads denied for the run; each turn's conversation is deleted once read.

The CLI signs in its own way (a subscription or a key it keeps), so nothing of
the user's account passes through here. The model answers with one JSON
object, ``{"tool": ..., "input": {...}}`` or ``{"stop": true, "success":
true|false, "message": ...}``, the same decision every :class:`AgentBackend`
returns; a stop whose ``success`` is not a JSON boolean says nothing of it. A
picture larger than ``max_image_side`` is scaled down before it is sent, and
the ``x`` / ``y`` of the answer are scaled back to the picture's own pixels.
What the model is shown of the steps so far is in the pixels of the picture
it sees: the ``x`` / ``y`` it gave, and the rectangles and centres of a
controls list (``{"controls": [...]}``), which is shown compactly, one control
per line, with a larger budget than other results; the trajectory keeps them
at full size.

Each call of the CLI starts afresh, so the model would see only the steps
taken, not what it thought when it took them: a decision carries a short
``note`` (what it saw and what it plans next, which the answer rule asks for),
the agent loop keeps it on the step, and the prompt shows the newest notes
beside their steps (see :mod:`._shown` for how many, and how long).
"""
import base64
import io
import json
import re
import shutil
import subprocess  # nosec B404  # reason: runs a model's CLI from a fixed argv, no shell
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from je_auto_control.utils.agent.agent_loop import AgentBackend
from je_auto_control.utils.agent.backends._shown import (
    COORDINATES, Scale, controls_of, controls_text, note_of, noted_steps, shown_arguments,
)
from je_auto_control.utils.agent.backends.base import AgentBackendError, stated_success
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: The model CLIs a backend can run.
CLI_PROVIDERS = ("claude", "codex", "agy")
#: The longest side of a picture sent to the model; a larger one is scaled down.
DEFAULT_MAX_IMAGE_SIDE = 1280
#: How long one turn of the CLI may take.
DEFAULT_TIMEOUT_S = 300.0
_PICTURE = "screenshot.png"
_REPLY = "reply.txt"
_HISTORY_STEPS = 30
_CLIPPED = 300
#: The characters the latest controls list may take in the prompt (an older one is clipped like any result).
_CONTROLS_BUDGET = 4000
_ERROR_TAIL = 600
#: How long deleting a turn's saved conversation may take.
_FORGET_TIMEOUT_S = 30.0
_ANSWER_RULE = (
    "Answer with exactly one JSON object and nothing else: "
    '{"tool": "<tool name>", "input": {<arguments>}, "note": "<what you see now and what you plan next>"} to act, '
    'or {"stop": true, "success": true, "message": "<what you see that shows the goal is met>"} to finish with '
    'the goal met, or {"stop": true, "success": false, "message": "<why it cannot be met>"} to give up. '
    '"success" is required when you stop. Keep the note to one or two sentences: you will be shown it beside '
    "this step next turn, and it is all you will remember of what you saw and planned (how long you have "
    "waited, what you counted, which part of the goal is done).")
Runner = Callable[..., Any]


@dataclass(frozen=True)
class CliCall:
    """One run of a model's CLI: its argv (no shell), what goes to its stdin, and where its answer is."""

    argv: List[str]
    stdin: str
    reply_file: Optional[Path] = None


def _clip(text: str) -> str:
    return text if len(text) <= _CLIPPED else text[:_CLIPPED] + "..."


def _tool_line(tool: Mapping[str, Any]) -> str:
    schema = tool.get("input_schema") or tool.get("parameters") or {}
    required = set(schema.get("required") or [])
    fields = [f"{name}{'' if name in required else '?'}: {spec.get('type', 'any')}"
              for name, spec in (schema.get("properties") or {}).items()]
    return f"- {tool.get('name')}({', '.join(fields)}): {_clip(str(tool.get('description') or ''))}"


def _step_line(number: int, step: Any, scale: float = 1.0, controls_budget: int = _CLIPPED) -> str:
    both: Scale = (scale, scale)
    arguments = json.dumps(shown_arguments(step.arguments or {}, both), ensure_ascii=False, default=str)
    controls = None if step.error else controls_of(step.result)
    if step.error:
        outcome = _clip(f"error: {step.error}")
    elif controls is not None:
        outcome = controls_text(controls, both, controls_budget)
    else:
        outcome = _clip(json.dumps(step.result, ensure_ascii=False, default=str))
    return f"{number}. {step.tool} {_clip(arguments)} -> {outcome}"


def _step_lines(steps: Sequence[Any], scale: float) -> List[str]:
    """Every step's line, the newest notes beside theirs; the latest controls list gets the larger budget."""
    latest = max((index for index, step in enumerate(steps)
                  if not step.error and controls_of(step.result) is not None), default=None)
    noted = set(noted_steps(steps))
    lines: List[str] = []
    for index, step in enumerate(steps):
        lines.append(_step_line(index + 1, step, scale, _CONTROLS_BUDGET if index == latest else _CLIPPED))
        if index in noted:
            lines.append(f"   your note when you chose it: {note_of(step.note)}")
    return lines


def build_prompt(instructions: str, tools: Sequence[Mapping[str, Any]], history: Sequence[Any],
                 size: Tuple[int, int], scale: float = 1.0) -> str:
    """The text of one turn: instructions, the tools, the steps so far and how to answer.

    ``scale`` maps the attached picture's pixels to the full-size ones; the steps' coordinates are shown divided
    by it, in the pixels of the picture the model sees.
    """
    steps = [step for step in history if getattr(step, "tool", None)][-_HISTORY_STEPS:]
    lines = [instructions.strip(), "", "Tools you may call (one per answer; ? marks an optional argument):"]
    lines += [_tool_line(tool) for tool in tools]
    lines += ["", "Steps taken so far, oldest first:"]
    lines += _step_lines(steps, scale) or ["None yet."]
    lines += ["", f"The attached image is the window as it is now, {size[0]} x {size[1]} pixels; x and y are "
                  "pixels of this image from its top-left corner.", _ANSWER_RULE]
    return "\n".join(lines)


def _first_object(text: str) -> Optional[Dict[str, Any]]:
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            value, _end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            value = None
        if isinstance(value, dict) and ("tool" in value or "stop" in value):
            return value
        start = text.find("{", start + 1)
    return None


def parse_decision(text: str, scale: float = 1.0) -> Dict[str, Any]:
    """The decision in a model's answer (code fences and words around it are allowed), ``x``/``y`` scaled back."""
    found = _first_object(text)
    if found is None:
        raise AgentBackendError(f"the model answered no decision: {_clip(text.strip())!r}")
    if found.get("stop"):
        decision: Dict[str, Any] = {"stop": True, "message": str(found.get("message") or "")}
        success = stated_success(found.get("success"))
        if success is not None:
            decision["success"] = success
        return decision
    given = found.get("input")
    arguments: Dict[str, Any] = dict(given) if isinstance(given, dict) else {}
    for key in COORDINATES:
        if isinstance(arguments.get(key), (int, float)) and not isinstance(arguments.get(key), bool):
            arguments[key] = round(arguments[key] * scale)
    decision = {"tool": str(found.get("tool")), "input": arguments}
    note = note_of(found.get("note"))
    if note is not None:
        decision["note"] = note
    return decision


def _fitted_picture(screenshot: Optional[bytes], max_side: int) -> Tuple[bytes, Tuple[int, int], float]:
    """The PNG to send, its size, and the factor that maps its pixels back to the picture's own."""
    if not screenshot:
        raise AgentBackendError("there is no picture of the window to show the model")
    from PIL import Image
    with Image.open(io.BytesIO(screenshot)) as picture:
        size = picture.size
        longest = max(size)
        if longest <= max_side:
            return screenshot, size, 1.0
        factor = max_side / longest
        fitted = picture.convert("RGB").resize((max(1, round(size[0] * factor)), max(1, round(size[1] * factor))))
    buffer = io.BytesIO()
    fitted.save(buffer, format="PNG")
    return buffer.getvalue(), fitted.size, 1.0 / factor


# --- the three CLIs ------------------------------------------------------------

def _claude(executable: str, prompt: str, picture: bytes, model: Optional[str], _folder: Path) -> CliCall:
    message = {"type": "user", "message": {"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                     "data": base64.b64encode(picture).decode("ascii")}},
        {"type": "text", "text": prompt}]}}
    argv = [executable, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--no-session-persistence", "--tools", "", "--strict-mcp-config"]
    return CliCall(argv + (["--model", model] if model else []), json.dumps(message) + "\n")


def _codex(executable: str, prompt: str, _picture: bytes, model: Optional[str], folder: Path) -> CliCall:
    argv = [executable, "exec", "--image", str(folder / _PICTURE), "--sandbox", "read-only", "--skip-git-repo-check",
            "--ephemeral", "--output-last-message", str(folder / _REPLY)]
    return CliCall(argv + (["--model", model] if model else []) + ["-"], prompt, folder / _REPLY)


#: What ``agy`` may not do for the run (its own permission rules, for this session only): run commands, write
#: files, call MCP servers or read the web. Its file viewer stays, to open the picture.
_AGY_SETTINGS = json.dumps({"permissions": {"allow": [], "deny": [
    "command(*)", "write_file(*)", "mcp(*)", "read_url(*)", "execute_url(*)", "download_url(*)", "unsandboxed(*)"]}})
_CONVERSATION_ID = re.compile(r"[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}")
_AGY_PICTURE = (f"The attached image is the file {_PICTURE} in your working folder: open it with your file viewer "
                "and look at it before you answer. Do not run commands or write files; only answer.")


def _agy(executable: str, prompt: str, _picture: bytes, model: Optional[str], _folder: Path) -> CliCall:
    message = {"event": "user", "message": {"role": "user", "content": [
        {"type": "text", "text": f"{prompt}\n{_AGY_PICTURE}"}]}}
    argv = [executable, "--print=", "--input-format", "stream-json", "--output-format", "stream-json",
            "--mode", "plan", "--settings", _AGY_SETTINGS]
    return CliCall(argv + (["--model", model] if model else []), json.dumps(message) + "\n")


def _claude_answer(stdout: str, _call: CliCall) -> str:
    for line in reversed(stdout.splitlines()):
        if '"type"' not in line:
            continue
        event = json.loads(line)
        if event.get("type") == "result":
            if event.get("is_error"):
                raise AgentBackendError(f"claude answered an error: {_clip(str(event.get('result')))}")
            return str(event.get("result") or "")
    raise AgentBackendError(f"claude gave no result: {_clip(stdout[-_ERROR_TAIL:])}")


def _codex_answer(_stdout: str, call: CliCall) -> str:
    if call.reply_file is None or not call.reply_file.is_file():
        raise AgentBackendError("codex wrote no answer")
    return call.reply_file.read_text(encoding="utf-8")


def _agy_result(stdout: str) -> Dict[str, Any]:
    for line in reversed(stdout.splitlines()):
        if '"event"' not in line:
            continue
        event = json.loads(line)
        if event.get("event") == "result" and isinstance(event.get("result"), dict):
            return event["result"]
    raise AgentBackendError(f"agy gave no result: {_clip(stdout[-_ERROR_TAIL:])}")


def _agy_answer(stdout: str, _call: CliCall) -> str:
    result = _agy_result(stdout)
    if result.get("error") or result.get("status") == "ERROR":
        raise AgentBackendError(f"agy answered an error: {_clip(str(result.get('error') or result.get('status')))}")
    return str(result.get("response") or "")


def _agy_forget(executable: str, stdout: str) -> Optional[List[str]]:
    """The command that deletes the turn's saved conversation, as ``claude`` and ``codex`` keep none."""
    try:
        conversation = str(_agy_result(stdout).get("conversation_id") or "")
    except (AgentBackendError, ValueError):
        return None
    if not _CONVERSATION_ID.fullmatch(conversation):
        return None
    return [executable, "conversations", "clean", "--yes", conversation]


@dataclass(frozen=True)
class _Provider:
    """How one CLI is run (``make``), how its answer is read (``read``), and what it leaves to delete (``forget``)."""

    make: Callable[..., CliCall]
    read: Callable[[str, CliCall], str]
    forget: Optional[Callable[[str, str], Optional[List[str]]]] = None


_PROVIDERS: Dict[str, _Provider] = {
    "claude": _Provider(_claude, _claude_answer),
    "codex": _Provider(_codex, _codex_answer),
    "agy": _Provider(_agy, _agy_answer, _agy_forget),
}


class CliAgentBackend(AgentBackend):
    """Decides each step by running a model's CLI in print mode, with the window's picture attached."""

    def __init__(self, provider: str, *, tools: Sequence[Mapping[str, Any]], model: Optional[str] = None,
                 executable: Optional[str] = None, timeout_s: float = DEFAULT_TIMEOUT_S,
                 system_prompt_builder: Optional[Callable[[str], str]] = None,
                 max_image_side: int = DEFAULT_MAX_IMAGE_SIDE, runner: Optional[Runner] = None) -> None:
        if provider not in _PROVIDERS:
            raise AgentBackendError(f"no CLI backend {provider!r}; one of {', '.join(CLI_PROVIDERS)}")
        if not tools:
            raise AgentBackendError("a CLI backend needs the tools the model may call")
        self._provider = provider
        self._tools = list(tools)
        self._model = model
        self._executable = executable
        self._timeout_s = float(timeout_s)
        self._build_system = system_prompt_builder or (lambda goal: f"Goal: {goal}")
        self._max_side = int(max_image_side)
        self._runner = runner or subprocess.run

    def _resolved_executable(self) -> str:
        found = shutil.which(self._executable or self._provider)
        if found is None:
            raise AgentBackendError(f"the {self._provider} CLI is not installed or not on PATH; install it and "
                                    "sign in, or name it with executable=")
        return found

    def decide_next_action(self, goal: str, screenshot: Optional[bytes], history: Sequence[Any]) -> Dict[str, Any]:
        """Run the CLI once and read its decision."""
        picture, size, scale = _fitted_picture(screenshot, self._max_side)
        prompt = build_prompt(self._build_system(goal), self._tools, history, size, scale)
        provider = _PROVIDERS[self._provider]
        executable = self._resolved_executable()
        with tempfile.TemporaryDirectory(prefix="ac-agent-cli-") as folder:
            workdir = Path(folder)
            (workdir / _PICTURE).write_bytes(picture)
            call = provider.make(executable, prompt, picture, self._model, workdir)
            completed = self._run(call, workdir)
            try:
                if completed.returncode != 0:
                    raise self._failure(completed, provider.read, call)
                return parse_decision(provider.read(completed.stdout or "", call), scale)
            finally:
                self._forget(provider, executable, completed.stdout or "", workdir)

    def _forget(self, provider: _Provider, executable: str, stdout: str, workdir: Path) -> None:
        """Delete what the turn left in the CLI's own history; a failure to is logged, never the turn's."""
        argv = provider.forget(executable, stdout) if provider.forget is not None else None
        if not argv:
            return
        try:
            self._runner(  # nosec B603  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit.dangerous-subprocess-use-audit  # reason: the resolved CLI, literals and a conversation id it printed (checked to be a UUID); no shell
                argv, input="", capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=_FORGET_TIMEOUT_S, cwd=str(workdir), check=False)
        except (subprocess.TimeoutExpired, OSError) as error:
            autocontrol_logger.warning("could not delete the %s CLI's conversation: %r", self._provider, error)

    def _failure(self, completed: Any, read: Callable[[str, CliCall], str], call: CliCall) -> AgentBackendError:
        """Why the CLI failed: its own error when its output says one (not signed in, a limit), else its tail."""
        prefix = f"the {self._provider} CLI exited {completed.returncode}"
        try:
            read(completed.stdout or "", call)
        except (AgentBackendError, ValueError) as error:
            if isinstance(error, AgentBackendError) and "answered an error" in str(error):
                return AgentBackendError(f"{prefix}: {error}")
        detail = (completed.stderr or completed.stdout or "")[-_ERROR_TAIL:]
        return AgentBackendError(f"{prefix}: {detail.strip()}")

    def _run(self, call: CliCall, workdir: Path) -> Any:
        try:
            completed = self._runner(  # nosec B603  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit.dangerous-subprocess-use-audit  # reason: argv is the resolved CLI plus literals, a temporary folder's paths and the spec's model name; no shell, the prompt goes to stdin
                call.argv, input=call.stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=self._timeout_s, cwd=str(workdir), check=False)
        except subprocess.TimeoutExpired as error:
            raise AgentBackendError(f"the {self._provider} CLI did not answer in {self._timeout_s:g} s") from error
        return completed
