"""The agent's CLI backends: each model's CLI is run in print mode with the picture attached, its answer read.

A recorded runner stands in for the CLI, so what is checked is the command
line, what goes to stdin, how the picture reaches the model, and how the
answer becomes a decision.
"""
import base64
import io
import json
import subprocess  # nosec B404  # reason: only TimeoutExpired is used, nothing is started
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from je_auto_control.utils.agent.agent_loop import AgentStep
from je_auto_control.utils.agent.backends.base import AgentBackendError
from je_auto_control.utils.agent.backends.cli import CliAgentBackend, build_prompt, parse_decision

_TOOLS = [{"name": "AC_background_desktop_click", "description": "Click at x, y of the picture.",
           "input_schema": {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"},
                                                             "window": {"type": "string"}},
                            "required": ["x", "y"]}}]


def _png(size=(200, 100)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (250, 250, 250)).save(buffer, format="PNG")
    return buffer.getvalue()


class _Runner:
    def __init__(self, stdout="", returncode=0, stderr="", reply=None) -> None:
        self.calls = []
        self.stdout, self.returncode, self.stderr, self.reply = stdout, returncode, stderr, reply

    def __call__(self, argv, **options):
        self.calls.append((list(argv), options))
        if self.reply is not None:
            reply_at = argv[argv.index("--output-last-message") + 1]
            with open(reply_at, "w", encoding="utf-8") as reply:
                reply.write(self.reply)
        return SimpleNamespace(returncode=self.returncode, stdout=self.stdout, stderr=self.stderr)


def _backend(provider, runner, **options):
    return CliAgentBackend(provider, tools=_TOOLS, executable=sys.executable, runner=runner, **options)


def _claude_result(text, error=False) -> str:
    return "\n".join([json.dumps({"type": "system", "subtype": "init"}),
                      json.dumps({"type": "result", "is_error": error, "result": text})])


def test_claude_is_run_in_print_mode_with_no_tools_and_the_picture_as_an_image_block():
    runner = _Runner(_claude_result('Clicking the field. {"tool": "AC_background_desktop_click", '
                                    '"input": {"x": 40, "y": 20}}'))
    decision = _backend("claude", runner, model="opus").decide_next_action("type hi", _png(), [])
    assert decision == {"tool": "AC_background_desktop_click", "input": {"x": 40, "y": 20}}
    argv, options = runner.calls[0]
    assert argv[1:4] == ["-p", "--input-format", "stream-json"]
    assert argv[argv.index("--tools") + 1] == "" and "--strict-mcp-config" in argv
    assert argv[-2:] == ["--model", "opus"]
    content = json.loads(options["input"])["message"]["content"]
    assert content[0]["type"] == "image" and base64.b64decode(content[0]["source"]["data"]) == _png()
    assert "Goal: type hi" in content[1]["text"] and "AC_background_desktop_click(x: integer" in content[1]["text"]
    assert "200 x 100 pixels" in content[1]["text"]


def test_codex_gets_the_picture_as_a_file_and_its_answer_is_read_from_the_last_message():
    runner = _Runner(reply='```json\n{"stop": true, "message": "saved: hello is shown"}\n```')
    decision = _backend("codex", runner).decide_next_action("type hi", _png(), [])
    assert decision == {"stop": True, "message": "saved: hello is shown"}
    argv, options = runner.calls[0]
    assert argv[1] == "exec" and argv[-1] == "-"
    assert argv[argv.index("--image") + 1].endswith("screenshot.png")
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert "Goal: type hi" in options["input"]


def test_gemini_reads_the_picture_by_an_at_reference_in_its_read_only_mode():
    runner = _Runner(json.dumps({"response": '{"tool": "AC_background_desktop_click", "input": {"x": 1, "y": 2}}'}))
    decision = _backend("gemini", runner).decide_next_action("type hi", _png(), [])
    assert decision["input"] == {"x": 1, "y": 2}
    argv, options = runner.calls[0]
    assert argv[1:3] == ["-p", "The window as it is now: @screenshot.png"]
    assert argv[argv.index("--approval-mode") + 1] == "plan"
    assert options["cwd"] and "Goal: type hi" in options["input"]


def test_a_large_picture_is_scaled_down_and_the_answers_coordinates_scaled_back():
    runner = _Runner(_claude_result('{"tool": "AC_background_desktop_click", "input": {"x": 640, "y": 100}}'))
    decision = _backend("claude", runner).decide_next_action("x", _png((2560, 400)), [])
    assert decision["input"] == {"x": 1280, "y": 200}
    sent = json.loads(runner.calls[0][1]["input"])["message"]["content"][0]["source"]["data"]
    with Image.open(io.BytesIO(base64.b64decode(sent))) as picture:
        assert picture.size == (1280, 200)


def test_the_steps_so_far_are_in_the_prompt_with_their_outcomes():
    history = [AgentStep(0, "AC_background_desktop_click", {"x": 1, "y": 2}, result={"ok": True}),
               AgentStep(1, "AC_background_desktop_click", {"x": 3, "y": 4}, error="TypeError: bad")]
    prompt = build_prompt("Goal: g", _TOOLS, history, (10, 20))
    assert '1. AC_background_desktop_click {"x": 1, "y": 2} -> {"ok": true}' in prompt
    assert "2. AC_background_desktop_click" in prompt and "error: TypeError: bad" in prompt


@pytest.mark.parametrize("answer", ["I am not sure.", '{"thought": "no decision"}', ""])
def test_an_answer_with_no_decision_is_an_error(answer):
    with pytest.raises(AgentBackendError, match="no decision"):
        parse_decision(answer)


def test_a_failing_cli_says_why():
    with pytest.raises(AgentBackendError, match="exited 1: not signed in"):
        _backend("codex", _Runner(returncode=1, stderr="not signed in")).decide_next_action("g", _png(), [])
    not_signed_in = _Runner(_claude_result("Not logged in - Please run /login", error=True), returncode=1)
    with pytest.raises(AgentBackendError, match="exited 1: claude answered an error: Not logged in"):
        _backend("claude", not_signed_in).decide_next_action("g", _png(), [])
    with pytest.raises(AgentBackendError, match="claude answered an error"):
        _backend("claude", _Runner(_claude_result("usage limit", error=True))).decide_next_action("g", _png(), [])
    with pytest.raises(AgentBackendError, match="gemini answered an error"):
        _backend("gemini", _Runner(json.dumps({"error": {"message": "Please set an Auth method"}}))) \
            .decide_next_action("g", _png(), [])

    def slow(argv, **options):
        raise subprocess.TimeoutExpired(argv, 1)
    with pytest.raises(AgentBackendError, match="did not answer in 1 s"):
        _backend("claude", slow, timeout_s=1).decide_next_action("g", _png(), [])
    with pytest.raises(AgentBackendError, match="not installed"):
        CliAgentBackend("claude", tools=_TOOLS, executable="no-such-cli-here", runner=_Runner()) \
            .decide_next_action("g", _png(), [])
    with pytest.raises(AgentBackendError, match="no picture"):
        _backend("claude", _Runner()).decide_next_action("g", None, [])
    with pytest.raises(AgentBackendError, match="no CLI backend"):
        CliAgentBackend("copilot", tools=_TOOLS)
