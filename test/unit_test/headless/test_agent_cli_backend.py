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
    assert argv[argv.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in argv
    assert argv[-2:] == ["--model", "opus"]
    content = json.loads(options["input"])["message"]["content"]
    assert content[0]["type"] == "image"
    assert base64.b64decode(content[0]["source"]["data"]) == _png()
    assert "Goal: type hi" in content[1]["text"]
    assert "AC_background_desktop_click(x: integer" in content[1]["text"]
    assert "200 x 100 pixels" in content[1]["text"]


def test_codex_gets_the_picture_as_a_file_and_its_answer_is_read_from_the_last_message():
    runner = _Runner(reply='```json\n{"stop": true, "message": "saved: hello is shown"}\n```')
    decision = _backend("codex", runner).decide_next_action("type hi", _png(), [])
    assert decision == {"stop": True, "message": "saved: hello is shown"}
    argv, options = runner.calls[0]
    assert argv[1] == "exec"
    assert argv[-1] == "-"
    assert argv[argv.index("--image") + 1].endswith("screenshot.png")
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert "Goal: type hi" in options["input"]


def _agy_result(response="", status="SUCCESS", error=None, conversation="0d6a3c1e-55aa-4b2b-9e0f-1f2e3d4c5b6a"):
    result = {"conversation_id": conversation, "status": status, "response": response}
    if error:
        result["error"] = error
    return "\n".join([json.dumps({"event": "init", "conversation_id": conversation, "init": {"tools": []}}),
                      json.dumps({"event": "step_update", "step_update": {"step_type": "agent_response"}}),
                      json.dumps({"event": "result", "result": result})])


def test_agy_opens_the_picture_as_a_file_in_plan_mode_with_its_commands_and_writes_denied():
    runner = _Runner(_agy_result('Looking. {"tool": "AC_background_desktop_click", "input": {"x": 1, "y": 2}}'))
    decision = _backend("agy", runner, model="gemini-4-neon-high").decide_next_action("type hi", _png(), [])
    assert decision["input"] == {"x": 1, "y": 2}
    argv, options = runner.calls[0]
    assert argv[1:6] == ["--print=", "--input-format", "stream-json", "--output-format", "stream-json"]
    assert argv[argv.index("--mode") + 1] == "plan"
    assert "--disable-slash-commands" not in argv          # it would switch plan mode off
    denied = json.loads(argv[argv.index("--settings") + 1])["permissions"]["deny"]
    assert {"command(*)", "write_file(*)", "mcp(*)", "read_url(*)"} <= set(denied)
    assert argv[-2:] == ["--model", "gemini-4-neon-high"]
    message = json.loads(options["input"])
    assert message["event"] == "user"
    assert [block["type"] for block in message["message"]["content"]] == ["text"]
    text = message["message"]["content"][0]["text"]
    assert "Goal: type hi" in text
    assert "screenshot.png" in text
    assert options["cwd"]


def test_agy_deletes_each_turns_conversation_once_it_is_read():
    runner = _Runner(_agy_result('{"stop": true, "success": true, "message": "ok"}'))
    _backend("agy", runner).decide_next_action("g", _png(), [])
    assert runner.calls[1][0][1:] == ["conversations", "clean", "--yes", "0d6a3c1e-55aa-4b2b-9e0f-1f2e3d4c5b6a"]


def test_agy_deletes_no_conversation_whose_id_it_cannot_trust():
    runner = _Runner(_agy_result('{"stop": true, "success": true, "message": "ok"}', conversation="--all"))
    _backend("agy", runner).decide_next_action("g", _png(), [])
    assert len(runner.calls) == 1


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
    assert "2. AC_background_desktop_click" in prompt
    assert "error: TypeError: bad" in prompt


@pytest.mark.parametrize("answer", ["I am not sure.", '{"thought": "no decision"}', ""])
def test_an_answer_with_no_decision_is_an_error(answer):
    with pytest.raises(AgentBackendError, match="no decision"):
        parse_decision(answer)


def _slow(argv, **_options):
    raise subprocess.TimeoutExpired(argv, 1)


_FAILURES = [
    ("codex", _Runner(returncode=1, stderr="not signed in"), {}, "exited 1: not signed in"),
    ("claude", _Runner(_claude_result("Not logged in - Please run /login", error=True), returncode=1), {},
     "exited 1: claude answered an error: Not logged in"),
    ("claude", _Runner(_claude_result("usage limit", error=True)), {}, "claude answered an error"),
    ("agy", _Runner(_agy_result(status="ERROR", error="not signed in"), returncode=1), {},
     "exited 1: agy answered an error: not signed in"),
    ("agy", _Runner("Error: something went wrong", returncode=2), {}, "exited 2: Error: something"),
    ("claude", _slow, {"timeout_s": 1}, "did not answer in 1 s"),
]


@pytest.mark.parametrize("provider, runner, options, message", _FAILURES)
def test_a_failing_cli_says_why(provider, runner, options, message):
    backend = _backend(provider, runner, **options)
    picture = _png()
    with pytest.raises(AgentBackendError, match=message):
        backend.decide_next_action("g", picture, [])


def test_a_missing_cli_a_missing_picture_and_an_unknown_provider_are_refused():
    missing = CliAgentBackend("claude", tools=_TOOLS, executable="no-such-cli-here", runner=_Runner())
    picture = _png()
    with pytest.raises(AgentBackendError, match="not installed"):
        missing.decide_next_action("g", picture, [])
    blind = _backend("claude", _Runner())
    with pytest.raises(AgentBackendError, match="no picture"):
        blind.decide_next_action("g", None, [])
    with pytest.raises(AgentBackendError, match="no CLI backend"):
        CliAgentBackend("copilot", tools=_TOOLS)


def test_a_stop_carries_whether_the_goal_was_met_and_the_answer_rule_asks_for_it():
    assert parse_decision('{"stop": true, "success": false, "message": "no save button"}') == {
        "stop": True, "success": False, "message": "no save button"}
    assert parse_decision('{"stop": true, "success": true, "message": "saved"}')["success"] is True
    assert "success" not in parse_decision('{"stop": true, "message": "saved"}')
    assert '"success": true' in build_prompt("Goal: g", _TOOLS, [], (10, 10))


def _controls_step():
    controls = [{"role": "button", "name": "Save", "value": None, "rect": [1000, 600, 200, 100],
                 "center": [1100, 650]},
                {"role": "edit", "name": "Body", "value": "hello" + chr(10) + "world", "rect": [0, 0, 400, 40],
                 "center": [200, 20]}]
    return AgentStep(0, "AC_background_desktop_controls", {}, result={"controls": controls})


def test_a_scaled_picture_shows_the_controls_and_the_clicks_in_its_own_pixels():
    history = [_controls_step(), AgentStep(1, "AC_background_desktop_click", {"x": 1100, "y": 650}, result={})]
    prompt = build_prompt("Goal: g", _TOOLS, history, (1280, 720), scale=2.0)
    assert 'button name="Save" at (550, 325)' in prompt
    assert 'edit name="Body" value="hello world" at (100, 10)' in prompt
    assert '2. AC_background_desktop_click {"x": 550, "y": 325}' in prompt
    assert history[0].result["controls"][0]["center"] == [1100, 650]       # the trajectory keeps full size


def test_a_long_controls_list_gets_a_larger_budget_than_other_results_and_says_what_it_cut():
    many = [{"role": "button", "name": f"Button number {index}", "center": [index, index]} for index in range(400)]
    history = [AgentStep(0, "AC_background_desktop_controls", {}, result={"controls": many})]
    prompt = build_prompt("Goal: g", _TOOLS, history, (100, 100))
    assert 'name="Button number 60"' in prompt
    assert "more controls not shown" in prompt
    assert "400 controls" in prompt


def test_the_backend_sends_the_scaled_controls_with_the_scaled_picture():
    runner = _Runner(_claude_result('{"stop": true, "success": true, "message": "ok"}'))
    decision = _backend("claude", runner).decide_next_action("x", _png((2560, 1440)), [_controls_step()])
    assert decision["success"] is True
    text = json.loads(runner.calls[0][1]["input"])["message"]["content"][1]["text"]
    assert 'button name="Save" at (550, 325)' in text

