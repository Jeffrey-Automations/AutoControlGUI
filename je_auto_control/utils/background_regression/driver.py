"""The agent's hands on a background desktop: the only tools it is given, bound to one desktop and program.

The agent of a regression run never reaches the user's desktop: its tools are
the background desktop's window tools alone (look, read the controls, click,
type, press keys, set text, invoke), every one bound to the run's own desktop
whatever ``session`` the model names, and aimed at the program's windows as
one picture: see
:mod:`je_auto_control.utils.background_desktop.window_tools`. Any other
command is refused, which the agent loop records as that step's error.
"""
from typing import Any, Callable, Dict, List, Optional

from je_auto_control.utils.agent.agent_loop import AgentBackend, FakeAgentBackend
from je_auto_control.utils.background_desktop.window_tools import WINDOW_TOOLS, bound_schema
from je_auto_control.utils.background_regression.spec import FAMILY_CLI, AgentSpec

#: The executor commands a regression's agent may call: its tool list for a model, too.
AGENT_TOOLS = WINDOW_TOOLS


def system_prompt(window_title: str) -> Callable[[str], str]:
    """The model's instructions for a run whose program shows ``window_title``."""
    def build(goal: str) -> str:
        return (
            "You test a program running on a background desktop that nobody watches. Each screenshot shows "
            f"the program's windows (its main window {window_title!r}, with its dialogs and menus where they "
            "lie) as that desktop drew them; x and y are pixels of that picture, from its top-left corner. A "
            "picture that says the program's windows are closed means the program has closed. Use only the "
            "AC_background_desktop_* tools you are given and leave their window argument out: a click, "
            "set_text or invoke goes to the window shown at that point, and typing and keys go to an open "
            "dialog, else to the main window, into the control that has the focus: click a field first when "
            "it may not. AC_background_desktop_controls lists the controls with their centres in the "
            "picture; prefer set_text / invoke there where the program exposes its controls. With each tool "
            "call say in a sentence what you see and what you plan next: it is kept as that step's note, and "
            "what you are shown of your earlier steps carries it (how long you have waited, what is done). "
            "When you are "
            "done, stop and say whether the goal was met: success true with what you saw that shows it, or "
            "success false with why it cannot be met. Finish with exactly one JSON object, "
            '{"stop": true, "success": true or false, "message": "..."}, and call no tool in that answer.'
            f"\n\nGoal: {goal}")
    return build


def agent_tool_schemas(dialect: str = "anthropic") -> List[Dict[str, Any]]:
    """The agent's tools as a model is shown them (``anthropic`` or ``openai`` shape), ``session`` left out."""
    from je_auto_control.utils.tool_use_schema import export_anthropic_tools, export_openai_tools
    if dialect == "openai":
        tools = export_openai_tools(only=list(AGENT_TOOLS))
        for tool in tools:
            tool["function"]["parameters"] = bound_schema(tool["function"]["parameters"])
        return tools
    tools = export_anthropic_tools(only=list(AGENT_TOOLS))
    for tool in tools:
        tool["input_schema"] = bound_schema(tool["input_schema"])
    return tools


def _model_backend(agent: AgentSpec, window_title: str) -> AgentBackend:
    options: Dict[str, Any] = {"system_prompt_builder": system_prompt(window_title)}
    if agent.model:
        options["model"] = agent.model
    if agent.via == "cli":
        from je_auto_control.utils.agent.backends.cli import CliAgentBackend
        return CliAgentBackend(FAMILY_CLI[agent.backend], tools=agent_tool_schemas(), executable=agent.executable,
                               timeout_s=agent.timeout_s, **options)
    if agent.backend == "anthropic":
        from je_auto_control.utils.agent.backends import AnthropicAgentBackend
        return AnthropicAgentBackend(tools=agent_tool_schemas(), **options)
    from je_auto_control.utils.agent.backends import OpenAIAgentBackend
    return OpenAIAgentBackend(tools=agent_tool_schemas("openai"), **options)


def make_backend(agent: AgentSpec, window_title: str, backend: Optional[AgentBackend] = None) -> AgentBackend:
    """The backend that drives the run: the one given, the spec's scripted decisions, or a model's."""
    if backend is not None:
        return backend
    if agent.backend == "scripted":
        return FakeAgentBackend(agent.decisions)
    return _model_backend(agent, window_title)
