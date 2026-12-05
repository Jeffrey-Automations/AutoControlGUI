"""Agent backends that ask a model through its own command-line tool in print mode, not through its API.

Each turn runs the model's CLI once, non-interactively, with the goal, the
tools it may call, the steps taken so far and the latest picture attached as
an image the model reads:

* ``claude``: Claude Code, ``claude -p`` with the picture as an image block
  of a ``stream-json`` message on stdin; no built-in tools and no MCP servers,
  so the model only answers;
* ``codex``: ``codex exec --image <file>`` in a read-only sandbox, the prompt
  on stdin and the answer read from ``--output-last-message``;
* ``gemini``: ``gemini -p`` with the prompt on stdin and the picture named by
  an ``@file`` reference, in its read-only ``plan`` approval mode.

The CLI signs in its own way (a subscription or a key it keeps), so nothing of
the user's account passes through here. The model answers with one JSON
object, ``{"tool": ..., "input": {...}}`` or ``{"stop": true, "message":
...}``, the same decision every :class:`AgentBackend` returns. A picture
larger than ``max_image_side`` is scaled down before it is sent, and the
``x`` / ``y`` of the answer are scaled back to the picture's own pixels.
"""
import base64
import io
import json
import shutil
import subprocess  # nosec B404  # reason: runs a model's CLI from a fixed argv, no shell
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from je_auto_control.utils.agent.agent_loop import AgentBackend
from je_auto_control.utils.agent.backends.base import AgentBackendError

#: The model CLIs a backend can run.
CLI_PROVIDERS = ("claude", "codex", "gemini")
#: The longest side of a picture sent to the model; a larger one is scaled down.
DEFAULT_MAX_IMAGE_SIDE = 1280
#: How long one turn of the CLI may take.
DEFAULT_TIMEOUT_S = 300.0
_PICTURE = "screenshot.png"
_REPLY = "reply.txt"
_HISTORY_STEPS = 30
_CLIPPED = 300
_ERROR_TAIL = 600
_COORDINATES = ("x", "y")
_ANSWER_RULE = (
    "Answer with exactly one JSON object and nothing else: "
    '{"tool": "<tool name>", "input": {<arguments>}} to act, or '
    '{"stop": true, "message": "<what you see that shows the goal is met, or why it cannot be>"} to finish.')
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


def _step_line(number: int, step: Any) -> str:
    arguments = json.dumps(step.arguments or {}, ensure_ascii=False, default=str)
    outcome = f"error: {step.error}" if step.error else json.dumps(step.result, ensure_ascii=False, default=str)
    return f"{number}. {step.tool} {_clip(arguments)} -> {_clip(outcome)}"


def build_prompt(instructions: str, tools: Sequence[Mapping[str, Any]], history: Sequence[Any],
                 size: Tuple[int, int]) -> str:
    """The text of one turn: instructions, the tools, the steps so far and how to answer."""
    steps = [step for step in history if getattr(step, "tool", None)][-_HISTORY_STEPS:]
    lines = [instructions.strip(), "", "Tools you may call (one per answer; ? marks an optional argument):"]
    lines += [_tool_line(tool) for tool in tools]
    lines += ["", "Steps taken so far, oldest first:"]
    lines += [_step_line(index, step) for index, step in enumerate(steps, 1)] or ["None yet."]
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
        return {"stop": True, "message": str(found.get("message") or "")}
    given = found.get("input")
    arguments: Dict[str, Any] = dict(given) if isinstance(given, dict) else {}
    for key in _COORDINATES:
        if isinstance(arguments.get(key), (int, float)) and not isinstance(arguments.get(key), bool):
            arguments[key] = round(arguments[key] * scale)
    return {"tool": str(found.get("tool")), "input": arguments}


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


def _gemini(executable: str, prompt: str, _picture: bytes, model: Optional[str], _folder: Path) -> CliCall:
    argv = [executable, "-p", f"The window as it is now: @{_PICTURE}", "--output-format", "json",
            "--approval-mode", "plan"]
    return CliCall(argv + (["--model", model] if model else []), prompt)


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


def _gemini_answer(stdout: str, _call: CliCall) -> str:
    answer = json.loads(stdout[stdout.find("{"):]) if "{" in stdout else {}
    if answer.get("error"):
        raise AgentBackendError(f"gemini answered an error: {_clip(str(answer['error'].get('message')))}")
    return str(answer.get("response") or "")


_PROVIDERS: Dict[str, Tuple[Callable[..., CliCall], Callable[[str, CliCall], str]]] = {
    "claude": (_claude, _claude_answer),
    "codex": (_codex, _codex_answer),
    "gemini": (_gemini, _gemini_answer),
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
        prompt = build_prompt(self._build_system(goal), self._tools, history, size)
        make, read = _PROVIDERS[self._provider]
        with tempfile.TemporaryDirectory(prefix="ac-agent-cli-") as folder:
            workdir = Path(folder)
            (workdir / _PICTURE).write_bytes(picture)
            call = make(self._resolved_executable(), prompt, picture, self._model, workdir)
            completed = self._run(call, workdir)
            if completed.returncode != 0:
                raise self._failure(completed, read, call)
            return parse_decision(read(completed.stdout or "", call), scale)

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
