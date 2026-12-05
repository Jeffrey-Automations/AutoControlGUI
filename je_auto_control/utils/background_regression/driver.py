"""The agent's hands on a background desktop: the only tools it is given, bound to one desktop and program.

The agent of a regression run never reaches the user's desktop: its tools are
the background desktop's window tools alone (look, read the controls, click,
type, press keys, set text, invoke), every one bound to the run's own desktop
whatever ``session`` the model names, and aimed at the program's windows as
one picture (see :mod:`.program_view`): a point goes to the window shown
there, keys to an open dialog or else the main window. A window the model
names must be one of the program's. Opening desktops, launching programs and
every other executor command are refused, which the agent loop records as
that step's error.
"""
from typing import Any, Callable, Dict, List, Mapping, Optional

from je_auto_control.utils.agent.agent_loop import AgentBackend, FakeAgentBackend
from je_auto_control.utils.background_desktop.desktop import DEFAULT_MAX_DEPTH, DEFAULT_MAX_NODES
from je_auto_control.utils.background_regression.errors import BackgroundRegressionError
from je_auto_control.utils.background_regression.program_view import ProgramView, rect_of
from je_auto_control.utils.background_regression.spec import FAMILY_CLI, AgentSpec

#: The executor commands a regression's agent may call: its tool list for a model, too.
AGENT_TOOLS = (
    "AC_background_desktop_windows", "AC_background_desktop_capture", "AC_background_desktop_controls",
    "AC_background_desktop_click", "AC_background_desktop_type", "AC_background_desktop_key",
    "AC_background_desktop_set_text", "AC_background_desktop_invoke",
)


class BackgroundTools:
    """Calls ``AC_background_desktop_*`` tools on one desktop, on its program's windows as one picture."""

    def __init__(self, view: ProgramView) -> None:
        self._view = view
        self._desktop = view.desktop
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

    def _named(self, window: Any) -> Optional[int]:
        """The window the model named (one of the program's), or None to use the program's picture."""
        return None if window in (None, "") else self._view.named(window)

    def _windows(self) -> Dict[str, Any]:
        windows = [dict(window) for window in self._view.windows()]
        frame = self._view.shown_frame()
        for window in windows:
            rect = rect_of(window)
            window["in_picture"] = [rect.left - frame.left, rect.top - frame.top, rect.width, rect.height]
        return {"windows": windows, "main": self._view.main.get("window")}

    def _capture(self, window: Any = None) -> Dict[str, Any]:
        named = self._named(window)
        if named is None:
            return self._view.picture().describe()
        return self._desktop.capture(named).describe()

    def _controls(self, window: Any = None, max_depth: Any = DEFAULT_MAX_DEPTH,
                  max_nodes: Any = DEFAULT_MAX_NODES) -> Dict[str, Any]:
        named = self._named(window)
        if named is None:
            return {"controls": self._view.controls(int(max_depth), int(max_nodes))}
        return {"controls": self._desktop.controls(named, int(max_depth), int(max_nodes))}

    def _at(self, act: Callable[..., Any], window: Any, x: Any, y: Any, *rest: Any) -> Any:
        """``act`` at a point: of the program's picture (the window shown there), or of a named window's own."""
        named = self._named(window)
        if named is None:
            return self._view.act_at(act, int(x), int(y), *rest)
        return act(named, int(x), int(y), *rest)

    def _click(self, x: Any, y: Any, window: Any = None, button: str = "left", double: Any = False) -> Any:
        return self._at(self._desktop.click, window, x, y, str(button), bool(double))

    def _type(self, text: str, window: Any = None) -> Any:
        named = self._named(window)
        return self._desktop.type_text(self._view.keyboard() if named is None else named, str(text))

    def _key(self, key: str, window: Any = None) -> Any:
        named = self._named(window)
        return self._desktop.press_key(self._view.keyboard() if named is None else named, str(key))

    def _set_text(self, x: Any, y: Any, text: str, window: Any = None) -> Any:
        return self._at(self._desktop.set_text, window, x, y, str(text))

    def _invoke(self, x: Any, y: Any, window: Any = None) -> Any:
        return self._at(self._desktop.invoke, window, x, y)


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
