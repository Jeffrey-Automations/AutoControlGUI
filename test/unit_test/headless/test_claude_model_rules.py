"""Each Claude model is sent the computer-use tool, output limit and price that are its own."""
import inspect
import io
from types import SimpleNamespace

import pytest
from PIL import Image

from je_auto_control.utils import claude_models
from je_auto_control.utils.agent import computer_use
from je_auto_control.utils.agent.backends import base
from je_auto_control.utils.agent.backends.anthropic import AnthropicAgentBackend
from je_auto_control.utils.agent.backends.anthropic_computer_use import ComputerUseAgentBackend
from je_auto_control.utils.cost_telemetry.pricing import estimate_usd, pricing_for
from je_auto_control.utils.executor import action_executor
from je_auto_control.utils.llm import planner
from je_auto_control.utils.llm.backends import anthropic_backend as llm_backend
from je_auto_control.utils.mcp_server.tools import (
    _handlers_automation_executor, _handlers_operations,
)
from je_auto_control.utils.vision.backends import anthropic_backend as vlm_backend
from je_auto_control.utils.vision.backends.base import VLMRequestError

_TOOLSET = "computer_toolset_20260801"
_BETA = "computer_20251124"
_FIRST = "computer_20250124"


class _Client:
    """Answers every request with one reply and keeps what it was sent."""

    def __init__(self, *content, stop_reason="end_turn"):
        self.sent = []
        self._reply = SimpleNamespace(content=list(content), stop_reason=stop_reason)
        self.messages = SimpleNamespace(create=self._create)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.sent.append(request)
        return self._reply


def _text(value):
    return SimpleNamespace(type="text", text=value)


def _png():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48)).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.mark.parametrize("model, tool", [
    ("claude-opus-5-6", _TOOLSET), ("claude-sonnet-5-6", _TOOLSET), ("claude-opus-5-5", _TOOLSET),
    ("claude-sonnet-5-5", _TOOLSET), ("claude-haiku-5-5", _TOOLSET), ("claude-fable-5-2", _TOOLSET),
    ("global.anthropic.claude-opus-5-6", _TOOLSET), ("claude-opus-6", _TOOLSET),
    ("claude-fable-5-1", _BETA), ("claude-opus-5", _BETA), ("claude-sonnet-5", _BETA), ("claude-opus-4-7", _BETA),
    ("claude-sonnet-4-6", _BETA), ("claude-opus-4-5-20251101", _BETA), ("my-deployment", _BETA),
    ("claude-haiku-4-5-20251001", _FIRST), ("claude-sonnet-4-5", _FIRST), ("claude-opus-4-1", _FIRST),
    ("claude-sonnet-4-20250514", _FIRST),
])
def test_a_model_is_sent_the_computer_tool_it_accepts(model, tool):
    client = _Client(_text("done"))
    backend = ComputerUseAgentBackend(display_width_px=800, display_height_px=600, client=client, model=model)
    assert backend.decide_next_action("look", _png(), [])["stop"] is True
    request = client.sent[0]
    assert request["tools"][0]["type"] == tool
    betas = {_BETA: ["computer-use-2025-11-24"], _FIRST: ["computer-use-2025-01-24"]}
    assert request.get("betas") == betas.get(tool)


def test_a_tool_version_the_caller_names_is_kept():
    client = _Client(_text("done"))
    backend = ComputerUseAgentBackend(display_width_px=800, display_height_px=600, client=client,
                                      model="claude-opus-5-5", tool_type=_BETA)
    backend.decide_next_action("look", _png(), [])
    assert client.sent[0]["tools"][0]["type"] == _BETA


@pytest.mark.parametrize("entry", [
    ComputerUseAgentBackend, AnthropicAgentBackend, computer_use.run_computer_use,
    action_executor._run_agent, action_executor._computer_use,
    action_executor._llm_plan_for_executor, action_executor._llm_run_for_executor,
    planner.plan_actions, planner.run_from_description, llm_backend.AnthropicLLMBackend.complete,
    _handlers_automation_executor.run_agent, _handlers_operations.computer_use,
])
def test_every_entry_point_leaves_room_for_thinking(entry):
    """1024 and 2048 were spent on thinking by the models that think first."""
    assert inspect.signature(entry).parameters["max_tokens"].default == claude_models.MAX_REPLY_TOKENS


@pytest.mark.parametrize("entry", [
    ComputerUseAgentBackend, computer_use.run_computer_use, action_executor._computer_use,
    _handlers_operations.computer_use,
])
def test_computer_use_has_one_default_model(entry):
    """The manual names it; the function, the command and the tool ran an older one."""
    assert inspect.signature(entry).parameters["model"].default == claude_models.COMPUTER_USE_MODEL


@pytest.mark.parametrize("reason", sorted(claude_models.INCOMPLETE_STOP_REASONS))
def test_no_call_of_an_unfinished_reply_runs(reason):
    call = SimpleNamespace(type="tool_use", id="1", name="AC_click_mouse", input={})
    backend = AnthropicAgentBackend(tools=[{"name": "AC_click_mouse"}], client=_Client(call, stop_reason=reason))
    with pytest.raises(base.AgentBackendError, match=reason):
        backend.decide_next_action("click", None, [])


def _vlm(client):
    backend = vlm_backend.AnthropicVLMBackend()
    backend._client, backend.available = client, True
    return backend


def test_the_locator_reads_an_answer_that_follows_thinking():
    client = _Client(SimpleNamespace(type="thinking", thinking=""), _text("12,34"))
    assert _vlm(client).locate(_png(), "the button", model="claude-opus-5-6") == (12, 34)
    assert client.sent[0]["max_tokens"] == claude_models.MAX_REPLY_TOKENS


@pytest.mark.parametrize("reason", ["max_tokens", "refusal"])
def test_the_locator_does_not_call_an_unfinished_reply_not_found(reason):
    backend = _vlm(_Client(SimpleNamespace(type="thinking", thinking=""), stop_reason=reason))
    picture = _png()
    with pytest.raises(VLMRequestError, match=reason):
        backend.locate(picture, "the button")


def test_the_planner_says_why_a_reply_was_not_finished(monkeypatch):
    warnings = []
    monkeypatch.setattr(llm_backend.autocontrol_logger, "warning", lambda text, *args: warnings.append(text % args))
    cut = SimpleNamespace(content=[_text('[["AC_click_mouse", {')], stop_reason="max_tokens")
    assert llm_backend._whole_text(cut) == ""
    assert "max_tokens" in warnings[0]
    assert llm_backend._whole_text(SimpleNamespace(content=[_text("[]")], stop_reason="end_turn")) == "[]"


@pytest.mark.parametrize("model, tokens_in, tokens_out, usd", [
    ("claude-opus-5-6", 1_000_000, 1_000_000, 24.0), ("claude-sonnet-5-6", 1_000_000, 1_000_000, 12.0),
    ("claude-sonnet-5-5", 1_000_000, 0, 2.0), ("claude-fable-5-2", 1_000_000, 1_000_000, 48.0),
    ("us.anthropic.claude-opus-5-6", 0, 1_000_000, 20.0),
    ("claude-haiku-5-5", 100_000, 10_000, 0.015), ("claude-haiku-5-5", 100_001, 10_000, 0.075001),
])
def test_the_current_models_have_a_price(model, tokens_in, tokens_out, usd):
    """They were counted as free."""
    assert estimate_usd(model, tokens_in, tokens_out) == pytest.approx(usd, abs=2e-6)


def test_every_default_model_has_a_price():
    for model in (claude_models.COMPUTER_USE_MODEL, llm_backend._DEFAULT_MODEL, vlm_backend._DEFAULT_MODEL):
        assert pricing_for(model) is not None
