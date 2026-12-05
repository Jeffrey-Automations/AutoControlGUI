"""The agent's hands on a background desktop: the only tools it is given, bound to one desktop and window.

The agent of a regression run never reaches the user's desktop: its tools are
the background desktop's window tools alone (look, read the controls, click,
type, press keys, set text, invoke), every one bound to the run's own desktop
whatever ``session`` the model names, and aimed at the program's window
unless the model names another window of that desktop. Opening desktops,
launching programs and every other executor command are refused, which the
agent loop records as that step's error.
"""
from typing import Any, Callable, Dict, List, Mapping, Optional

from je_auto_control.utils.agent.agent_loop import AgentBackend, FakeAgentBackend
from je_auto_control.utils.background_desktop.desktop import DEFAULT_MAX_DEPTH, DEFAULT_MAX_NODES
from je_auto_control.utils.background_regression.errors import BackgroundRegressionError
from je_auto_control.utils.background_regression.spec import FAMILY_CLI, AgentSpec

#: The executor commands a regression's agent may call: its tool list for a model, too.
AGENT_TOOLS = (
    "AC_background_desktop_windows", "AC_background_desktop_capture", "AC_background_desktop_controls",
    "AC_background_desktop_click", "AC_background_desktop_type", "AC_background_desktop_key",
    "AC_background_desktop_set_text", "AC_background_desktop_invoke",
)


class BackgroundTools:
    """Calls ``AC_background_desktop_*`` tools on one desktop, on its program's window by default."""

    def __init__(self, desktop: Any, window: Any) -> None:
        self._desktop = desktop
        self._window = window
        self._handlers: Dict[str, Callable[..., Any]] = {
            "AC_background_desktop_windows": self._windows,
            "AC_background_desktop_capture": self._capture,
            "AC_background_desktop_controls": self._controls,
            "AC_background_desktop_click": self._click,
            "AC_background_desktop_type": self._type,
            "AC_background_desktop_key": self._key,
            "AC_background_desktop_set_text": self._set_text,
            "AC_background_desktop_invoke": self._invoke,
        }

    def __call__(self, name: str, arguments: Mapping[str, Any]) -> Any:
        """Run one tool call; the desktop is the run's own, whatever ``session`` says."""
        handler = self._handlers.get(str(name))
        if handler is None:
            raise BackgroundRegressionError(
                f"{name} is not a tool of this run; the agent may call only {', '.join(AGENT_TOOLS)}")
        call = {key: value for key, value in dict(arguments).items() if key != "session"}
        return handler(**call)

    def _aim(self, window: Any) -> Any:
        return self._window if window in (None, "") else window

    def _windows(self) -> Dict[str, Any]:
        return {"windows": self._desktop.windows()}

    def _capture(self, window: Any = None) -> Dict[str, Any]:
        return self._desktop.capture(self._aim(window)).describe()

    def _controls(self, window: Any = None, max_depth: Any = DEFAULT_MAX_DEPTH,
                  max_nodes: Any = DEFAULT_MAX_NODES) -> Dict[str, Any]:
        return {"controls": self._desktop.controls(self._aim(window), int(max_depth), int(max_nodes))}

    def _click(self, x: Any, y: Any, window: Any = None, button: str = "left", double: Any = False) -> Any:
        return self._desktop.click(self._aim(window), int(x), int(y), str(button), bool(double))

    def _type(self, text: str, window: Any = None) -> Any:
        return self._desktop.type_text(self._aim(window), str(text))

    def _key(self, key: str, window: Any = None) -> Any:
        return self._desktop.press_key(self._aim(window), str(key))

    def _set_text(self, x: Any, y: Any, text: str, window: Any = None) -> Any:
        return self._desktop.set_text(self._aim(window), int(x), int(y), str(text))

    def _invoke(self, x: Any, y: Any, window: Any = None) -> Any:
        return self._desktop.invoke(self._aim(window), int(x), int(y))


def system_prompt(window_title: str) -> Callable[[str], str]:
    """The model's instructions for a run whose program shows ``window_title``."""
    def build(goal: str) -> str:
        return (
            "You test a program running on a background desktop that nobody watches. Each screenshot is "
            f"the program's window ({window_title!r}) as that desktop drew it; x and y are pixels of that "
            "picture, from its top-left corner. Use only the AC_background_desktop_* tools you are given; "
            "the window defaults to the program's, so leave it out unless a dialog opens in another window "
            "(AC_background_desktop_windows lists them). Typing goes to the control that has the focus: click "
            "a field first when it may not. Prefer "
            "AC_background_desktop_controls with set_text / invoke where the program exposes its controls. "
            "When the goal is met, stop and say what you saw that shows it; if it cannot be met, stop and "
            f"say why.\n\nGoal: {goal}")
    return build


def _without_session(schema: Dict[str, Any]) -> Dict[str, Any]:
    """A tool's argument schema without ``session``: the run fills it in, so the model never names one."""
    trimmed = dict(schema)
    trimmed["properties"] = {name: spec for name, spec in (schema.get("properties") or {}).items()
                             if name != "session"}
    if "required" in schema:
        trimmed["required"] = [name for name in schema["required"] if name != "session"]
    return trimmed


def agent_tool_schemas(dialect: str = "anthropic") -> List[Dict[str, Any]]:
    """The agent's tools as a model is shown them (``anthropic`` or ``openai`` shape), ``session`` left out."""
    from je_auto_control.utils.tool_use_schema import export_anthropic_tools, export_openai_tools
    if dialect == "openai":
        tools = export_openai_tools(only=list(AGENT_TOOLS))
        for tool in tools:
            tool["function"]["parameters"] = _without_session(tool["function"]["parameters"])
        return tools
    tools = export_anthropic_tools(only=list(AGENT_TOOLS))
    for tool in tools:
        tool["input_schema"] = _without_session(tool["input_schema"])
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
