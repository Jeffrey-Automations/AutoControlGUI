"""A model's notes across turns, and its earlier steps shown in the pixels of the picture it sees.

The CLI backends start afresh every turn, so a decision's ``note`` is kept on
its step and shown again beside it; the API backends keep it too. A backend
that scales the screenshot shows controls in the picture's pixels. Stand-in
clients and runners only: no model is asked.
"""
import io
import json
import sys
from types import SimpleNamespace

from PIL import Image

from je_auto_control.utils.agent.agent_loop import MAX_NOTE_CHARS, AgentLoop, AgentStep, FakeAgentBackend
from je_auto_control.utils.agent.backends import AnthropicAgentBackend, OpenAIAgentBackend
from je_auto_control.utils.agent.backends._shown import NOTE_CHARS, NOTES_SHOWN
from je_auto_control.utils.agent.backends.base import summarise_steps
from je_auto_control.utils.agent.backends.cli import CliAgentBackend, build_prompt, parse_decision

_CLICK = {"name": "AC_background_desktop_click", "description": "Click.",
          "input_schema": {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}}}}
_CONTROLS = [{"role": "button", "name": "Save", "rect": [3000, 1800, 200, 100], "center": [3100, 1850]},
             {"role": "edit", "name": "Body", "value": "hello", "rect": [0, 0, 400, 40], "center": [200, 20]}]


def _png(size) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (240, 240, 240)).save(buffer, format="PNG")
    return buffer.getvalue()


# --- the loop keeps a decision's note on its step -----------------------

def test_the_loop_keeps_each_decisions_note_on_its_step_and_cuts_a_long_one():
    long_note = "waited " * 200
    backend = FakeAgentBackend([
        {"tool": "AC_click", "input": {}, "note": "  the loading bar is at 40%; wait  "},
        {"tool": "AC_click", "input": "not an object", "note": long_note},
        {"tool": "AC_click", "input": {}},
        {"stop": True, "success": True, "message": "done", "note": "the bar is gone"}])
    result = AgentLoop(backend, tool_runner=lambda _name, _args: {"ok": True}, screenshot_fn=lambda: None).run("g")
    notes = [step.note for step in result.steps]
    assert notes[0] == "the loading bar is at 40%; wait"
    assert len(notes[1]) == MAX_NOTE_CHARS + len("...")
    assert notes[2] is None
    assert notes[3] == "the bar is gone"


# --- the CLI backend: asked for, read, shown again ----------------------

def test_the_answer_rule_asks_for_a_note_and_a_decision_carries_it_flattened():
    assert '"note"' in build_prompt("Goal: g", [_CLICK], [], (10, 10))
    decision = parse_decision('{"tool": "AC_background_desktop_click", "input": {"x": 1, "y": 2}, '
                              '"note": "the menu is open;\\n next: Save"}')
    assert decision["note"] == "the menu is open; next: Save"
    assert "note" not in parse_decision('{"tool": "AC_background_desktop_click", "input": {}, "note": 3}')


def test_the_prompt_shows_the_newest_notes_beside_their_steps_cut_to_their_length():
    history = [AgentStep(index, "AC_background_desktop_capture", {}, result={}, note=f"note number {index}")
               for index in range(NOTES_SHOWN + 3)]
    history.append(AgentStep(len(history), "AC_background_desktop_capture", {}, result={}, note="x" * 900))
    prompt = build_prompt("Goal: g", [_CLICK], history, (10, 10))
    assert "note number 0" not in prompt                                   # past the newest NOTES_SHOWN
    assert "note number 10" in prompt
    lines = prompt.splitlines()
    step = lines.index(next(line for line in lines if line.startswith("11. ")))
    assert lines[step + 1] == "   your note when you chose it: note number 10"
    assert ("x" * NOTE_CHARS + "...") in prompt
    assert ("x" * (NOTE_CHARS + 1)) not in prompt


class _Runner:
    def __init__(self, answers) -> None:
        self.answers = list(answers)
        self.inputs = []

    def __call__(self, argv, **options):
        self.inputs.append(options["input"])
        event = {"type": "result", "is_error": False, "result": self.answers.pop(0)}
        return SimpleNamespace(returncode=0, stdout=json.dumps(event), stderr="")


def test_a_cli_run_shows_the_model_its_own_note_on_the_next_turn():
    runner = _Runner(['{"tool": "AC_background_desktop_click", "input": {"x": 5, "y": 5}, '
                      '"note": "a loading screen; I will wait and count to 3"}',
                      '{"stop": true, "success": true, "message": "loaded"}'])
    backend = CliAgentBackend("claude", tools=[_CLICK], executable=sys.executable, runner=runner)
    result = AgentLoop(backend, tool_runner=lambda _name, _args: {}, screenshot_fn=lambda: _png((40, 30))).run("g")
    assert result.steps[0].note == "a loading screen; I will wait and count to 3"
    second = json.loads(runner.inputs[1])["message"]["content"][1]["text"]
    assert "your note when you chose it: a loading screen; I will wait and count to 3" in second


# --- the API backends ----------------------------------------------------

class _AnthropicClient:
    def __init__(self, responses) -> None:
        self.responses = list(responses)
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(json.loads(json.dumps(kwargs["messages"], default=str)))
        return self.responses.pop(0)


def _tool_turn(tool_id, x, y, text=None):
    content = [{"type": "text", "text": text}] if text else []
    content.append({"type": "tool_use", "name": "AC_background_desktop_click", "input": {"x": x, "y": y},
                    "id": tool_id})
    return SimpleNamespace(content=content, stop_reason="tool_use")


def _tool_result(messages):
    return next(block for message in messages if isinstance(message.get("content"), list)
                for block in message["content"] if isinstance(block, dict) and block.get("type") == "tool_result")


def test_anthropic_shows_a_controls_result_in_the_scaled_pictures_pixels_and_keeps_the_note():
    client = _AnthropicClient([_tool_turn("t1", 775, 462, "The Save button is at the bottom right."),
                               SimpleNamespace(content=[{"type": "text", "text": "done"}], stop_reason="end_turn")])
    backend = AnthropicAgentBackend(tools=[_CLICK], client=client, model="claude-opus-4-1")    # standard tier
    picture = _png((2912, 1638))                                    # fitted to half: 1456 x 819
    decision = backend.decide_next_action("g", picture, [])
    assert decision["input"] == {"x": 1550, "y": 924}             # back to full size
    assert decision["note"] == "The Save button is at the bottom right."
    controls = AgentStep(0, "AC_background_desktop_controls", {}, result={"controls": _CONTROLS})
    backend.decide_next_action("g", picture, [controls])
    shown = _tool_result(client.calls[1])["content"]
    assert 'button name="Save" at (1550, 925)' in shown
    assert 'edit name="Body" value="hello" at (100, 10)' in shown
    assert controls.result["controls"][0]["center"] == [3100, 1850]        # the trajectory keeps full size
    tool_use = next(block for block in client.calls[1][1]["content"] if block.get("type") == "tool_use")
    assert tool_use["input"] == {"x": 775, "y": 462}               # the model's own call, as it gave it


def test_a_restarted_anthropic_history_lists_the_steps_in_the_pictures_pixels_with_their_notes():
    steps = [AgentStep(0, "AC_background_desktop_click", {"x": 1550, "y": 924}, result={}, note="opening Save"),
             AgentStep(1, "AC_background_desktop_controls", {}, result={"controls": _CONTROLS})]
    summary = summarise_steps("g", steps, (2.0, 2.0))
    assert '1. AC_background_desktop_click {"x": 775, "y": 462}' in summary
    assert "   your note when you chose it: opening Save" in summary
    assert 'button name="Save" at (1550, 925)' in summary


def test_openai_keeps_the_text_beside_a_tool_call_as_its_note_and_shows_controls_compactly():
    call = SimpleNamespace(id="c1", type="function",
                           function=SimpleNamespace(name="AC_background_desktop_click", arguments='{"x": 1, "y": 2}'))
    first = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content="Clicking the field first.", tool_calls=[call], refusal=None), finish_reason="tool_calls")])
    last = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content="done", tool_calls=[], refusal=None), finish_reason="stop")])
    calls = []
    responses = [first, last]

    def create(**kwargs):
        calls.append(json.loads(json.dumps(kwargs["messages"], default=str)))
        return responses.pop(0)

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    tools = [{"type": "function", "function": {"name": "AC_background_desktop_click", "parameters": {}}}]
    backend = OpenAIAgentBackend(tools=tools, client=client)
    decision = backend.decide_next_action("g", None, [])
    assert decision["note"] == "Clicking the field first."
    backend.decide_next_action("g", None, [AgentStep(0, "AC_background_desktop_controls", {},
                                                     result={"controls": _CONTROLS})])
    tool_message = next(message for message in calls[1] if message.get("role") == "tool")
    assert 'button name="Save" at (3100, 1850)' in tool_message["content"]
