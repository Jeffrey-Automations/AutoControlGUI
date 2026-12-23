"""A managed task's program on a hidden desktop of its own, inside the task's helper process.

Opening the target opens the desktop and starts the profile's program on it; closing it, or losing the
helper, ends both. The user's desktop is never observed nor touched: input goes to the program as window
messages, and an action during which one of its windows was in the user's foreground is not accepted.
"""
from __future__ import annotations

import time
from typing import Any, Callable, ClassVar, Mapping, NoReturn

from je_auto_control.utils.agent_runtime.background_desktop_profile import (
    BACKGROUND_DESKTOP_TOOLS, background_desktop_settings, profile_probe,
)
from je_auto_control.utils.agent_runtime.errors import AgentControlBusy, AgentEffectUnknown, AgentTaskError
from je_auto_control.utils.agent_runtime.models import AgentTaskSpec
from je_auto_control.utils.agent_runtime.policy import TaskPolicy
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopBusy, BackgroundDesktopError
from je_auto_control.utils.background_desktop.program_view import ProgramView, rect_of
from je_auto_control.utils.background_desktop.window_tools import WAIT_TOOL, BackgroundTools
from je_auto_control.utils.exception.cancellation import cancellation_checkpoint
from je_auto_control.utils.process_memory.located_probe import ProgramProbe, ProgramProbeError

#: How long a program that is busy is given to answer again before it is called stuck.
ANSWER_S = 5.0
#: What is kept back from an action's time, so that the program's own answer arrives before the deadline.
_MARGIN_S = 1.0
_MAX_DEPTH = 12
_MAX_ELEMENTS = 200


def _hidden_desktop() -> Any:
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    return BackgroundDesktop(mode="hidden")


class BackgroundDesktopTarget:
    """Drives one program, started here, through the window tools its task was granted."""

    #: What a task on this target may be granted.
    granted: ClassVar[frozenset[str]] = BACKGROUND_DESKTOP_TOOLS

    def __init__(self, *, open_desktop: Callable[[], Any] = _hidden_desktop) -> None:
        self._open_desktop = open_desktop
        self._settings: dict[str, Any] | None = None
        self._probe: ProgramProbe | None = None
        self._spec: AgentTaskSpec | None = None
        self._desktop: Any = None
        self._launched: int | None = None
        self._view: ProgramView | None = None
        self._tools: BackgroundTools | None = None

    def bind(self, settings: Mapping[str, Any]) -> None:
        """Take the profile's settings; an open target keeps the ones it was opened with."""
        checked = background_desktop_settings(dict(settings))
        if self._desktop is not None and checked != self._settings:
            raise AgentTaskError("an open background desktop cannot change its program")
        self._settings, self._probe = checked, profile_probe(checked)

    # --- opening ----------------------------------------------------------

    def ready(self, spec: AgentTaskSpec) -> tuple[bool, str]:
        """Open the desktop and start the program, once; its window must show within the profile's time."""
        if self._settings is None:
            raise AgentTaskError("a background desktop target requires its host profile")
        if spec.apps or not set(spec.allowed_tools) <= self.granted:
            return False, "one or more tools or applications are outside the background desktop adapter"
        if self._desktop is not None:
            if spec != self._spec:
                raise AgentTaskError("an open background desktop cannot change its task")
            return True, ""
        try:
            self._desktop, self._spec = self._open_desktop(), spec
        except BackgroundDesktopBusy as error:
            raise AgentControlBusy(str(error)) from error
        try:
            self._start(self._settings, spec)
        except BaseException:  # reason: a program that did not start leaves no desktop behind
            self.cleanup()
            raise
        return True, ""

    def _start(self, settings: dict[str, Any], spec: AgentTaskSpec) -> None:
        started = self._desktop.launch(settings["program"], settings.get("working_directory"),
                                       settings["chromium"], settings["electron"],
                                       unmodified=self._probe is not None)
        self._launched = started["pid"]
        self._desktop.wait_window(settings.get("window"), timeout=min(settings["start_seconds"], _within(spec)))
        view = ProgramView(self._desktop, settings.get("window"))
        if view.find_main() is None:
            raise AgentTaskError("the program's window closed while it was starting")
        self._view, self._tools = view, BackgroundTools(view, tuple(sorted(BACKGROUND_DESKTOP_TOOLS)))

    # --- looking ----------------------------------------------------------

    def _opened(self) -> tuple[AgentTaskSpec, ProgramView, BackgroundTools]:
        if self._spec is None or self._view is None or self._tools is None:
            raise AgentTaskError("the background desktop is not open")
        return self._spec, self._view, self._tools

    def _require_answer(self, view: ProgramView, limit: float) -> list[dict[str, Any]]:
        """The program's windows, once the one it is driven through answers; a stuck program is reported."""
        limit = min(ANSWER_S, limit)
        deadline = time.monotonic() + limit
        while True:
            listed = view.windows()
            if not listed or self._answers(view):
                return listed
            if time.monotonic() >= deadline:
                raise AgentTaskError(f"the program does not answer: its window has handled no message for "
                                     f"{limit:g} seconds")
            cancellation_checkpoint()
            time.sleep(0.1)

    def _answers(self, view: ProgramView) -> bool:
        try:
            return bool(self._desktop.answers(view.keyboard()))
        except BackgroundDesktopError:                  # it closed between the two reads: look again
            return False

    def observe(self) -> dict[str, Any]:
        """The program's windows and controls, in the pixels of the picture its points refer to.

        Text in edit fields is left out; a task that needs it is granted ``AC_background_desktop_controls``.
        With a probe, ``program_fields`` holds what it finds in the program, or why it could not: help for
        choosing the next step, and no evidence that anything is done.
        """
        spec, view, _tools = self._opened()
        listed = self._require_answer(view, _within(spec))
        elements, readable = self._elements(view) if listed else ([], False)
        result: dict[str, Any] = {
            "identity": {"desktop": self._desktop.name, "programs": self._programs(),
                         "coordinate_space": "program_picture"},
            "windows": [{"window": window.get("window"), "title": window.get("title"),
                         "rect": rect_of(window).as_list()} for window in listed],
            "closed": not listed, "elements": elements, "semantic_observation": readable, "text_redacted": True}
        if self._probe is not None:
            result["program_fields"] = self._program_fields(self._probe)
        if spec.options.get("vision"):
            result["image"] = _picture(view, elements)
        return result

    def _program_fields(self, probe: ProgramProbe) -> dict[str, Any]:
        try:
            return {"values": dict(self._desktop.state(probe=probe).fields), "proves_completion": False}
        except (BackgroundDesktopError, ProgramProbeError) as error:
            return {"unavailable": str(error), "proves_completion": False}

    def _programs(self) -> list[int]:
        return sorted(int(entry["pid"]) for entry in self._desktop.processes())

    @staticmethod
    def _elements(view: ProgramView) -> tuple[list[dict[str, Any]], bool]:
        """The controls, and whether the program shows any to accessibility at all."""
        try:
            controls = view.controls(_MAX_DEPTH, _MAX_ELEMENTS)
        except BackgroundDesktopError:
            return [], False
        elements: list[dict[str, Any]] = []
        for control in controls:
            password = bool(control.get("password")) or "password" in str(control.get("role", "")).casefold()
            elements.append({"index": len(elements), "role": control.get("role", ""),
                             "name": "[redacted]" if password else control.get("name", ""),
                             "native_id": control.get("automation_id", ""), "bounds": control.get("rect"),
                             "enabled": bool(control.get("enabled", True)), "window": control.get("window"),
                             "is_password": password})
        return elements, bool(elements)

    # --- acting ------------------------------------------------------------

    def perform(self, name: str, arguments: Mapping[str, Any]) -> Any:
        """Run one granted window tool on the program, and only while the user's desktop is left alone."""
        spec, view, tools = self._opened()
        TaskPolicy(spec).check(name, arguments)
        if name not in BACKGROUND_DESKTOP_TOOLS:
            raise AgentTaskError("command is outside the background desktop adapter")
        deadline = time.monotonic() + _within(spec)
        self._require_answer(view, _within(spec))
        with self._desktop.watch_noninterference() as watch:
            result = tools(name, _bounded_wait(name, arguments, deadline))
        if watch.evidence.disturbed:
            raise AgentEffectUnknown(f"the user's desktop was disturbed: {watch.evidence.detail}")
        return result

    def validate_input(self, _event: dict[str, Any]) -> NoReturn:
        """Real mouse and keyboard input belongs to the user; nothing here may send any."""
        raise AgentTaskError("background desktop tasks cannot send desktop input")

    def verify_browser(self, _clause: Mapping[str, Any]) -> NoReturn:
        """There is no managed browser session behind this target."""
        raise AgentTaskError("browser verification is unavailable on this target")

    def cleanup(self) -> None:
        """Close the desktop, which ends the program and everything it started. Safe to call twice."""
        desktop, self._desktop = self._desktop, None
        self._view = self._tools = self._spec = self._launched = None
        if desktop is not None:
            desktop.close()


def _within(spec: AgentTaskSpec) -> float:
    """The most a wait may take for its result to arrive inside the action's own deadline."""
    allowed = float(spec.budget.action_seconds)
    return max(allowed - _MARGIN_S, allowed / 2)


def _bounded_wait(name: str, arguments: Mapping[str, Any], deadline: float) -> dict[str, Any]:
    call = dict(arguments)
    if name == WAIT_TOOL:
        from je_auto_control.utils.background_desktop._wait import DEFAULT_WAIT_S
        call["timeout"] = max(0.0, min(float(call.get("timeout", DEFAULT_WAIT_S)), deadline - time.monotonic()))
    return call


def _picture(view: ProgramView, elements: list[dict[str, Any]]) -> dict[str, Any]:
    from je_auto_control.utils.agent_runtime.targets import observation_image
    return observation_image(view.picture(shown=True).image.convert("RGB"), elements, (0, 0), "program_picture")
