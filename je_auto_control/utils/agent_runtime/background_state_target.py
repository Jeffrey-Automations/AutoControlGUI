"""A managed task on a program that says how it is: read its state, run one step, read the state again.

The program is opened and driven as :class:`BackgroundDesktopTarget` does it. What a task observes is the
state the program publishes, with its revision, and what it may do is one of the profile's named steps. A
step is sent only while the program is at the very state the task was shown, and only a state published after
it can say that it worked. The program could still change on its own between that look and the first input,
so a step's receipt says ``non_atomic``. A step that writes puts one command on the program's control page:
the program reads it, decides, and answers with its state like after any other step.
"""
from __future__ import annotations

import hashlib
import time
import uuid
from typing import Any, ClassVar, Mapping, NoReturn

from je_auto_control.utils.agent_runtime.background_desktop_steps import STEP_TOOL, BoundStep, bind_step
from je_auto_control.utils.agent_runtime.background_desktop_target import (
    BackgroundDesktopTarget, _bounded_wait, _within,
)
from je_auto_control.utils.agent_runtime.errors import AgentEffectUnknown, AgentObservationStale, AgentTaskError
from je_auto_control.utils.agent_runtime.models import AgentTaskSpec
from je_auto_control.utils.agent_runtime.policy import TaskPolicy
from je_auto_control.utils.agent_runtime.semantic_target import SemanticReceipt, SemanticSnapshot, SemanticTarget
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.exception.cancellation import cancellation_checkpoint
from je_auto_control.utils.state_page.control import ControlPageError
from je_auto_control.utils.state_page.page import PageState, StatePageError

ADAPTER_ID = "state-page"
SOURCE = "state_page"


class BackgroundStateTarget(BackgroundDesktopTarget, SemanticTarget):
    """Drives one program, started here, by the profile's steps and the state the program publishes."""

    granted: ClassVar[frozenset[str]] = frozenset({STEP_TOOL})

    # --- opening ----------------------------------------------------------

    def bind(self, settings: Mapping[str, Any]) -> None:
        """Take the profile's settings, which must describe the program's state."""
        super().bind(settings)
        if self._settings is None or "state" not in self._settings:
            raise AgentTaskError("this target requires a profile with a state and steps")

    def _start(self, settings: dict[str, Any], spec: AgentTaskSpec) -> None:
        deadline = time.monotonic() + min(settings["start_seconds"], _within(spec))
        super()._start(settings, spec)
        try:
            self._desktop.state({}, timeout=max(0.0, deadline - time.monotonic()))
        except (BackgroundDesktopError, StatePageError) as error:
            raise AgentTaskError(f"the program did not publish its state while it was starting: {error}") from error

    # --- looking ----------------------------------------------------------

    def _snapshot(self, state: PageState, started: float) -> SemanticSnapshot:
        """The fields the profile lets a task read, under the identity of the process that published them."""
        spec, settings = self._spec, self._settings
        if spec is None or settings is None:
            raise AgentTaskError("the background desktop is not open")
        wanted = settings["state"]
        if (state.schema, state.version) != (wanted["schema"], wanted["version"]):
            raise AgentTaskError(f"the program publishes another state than the profile's {wanted['schema']} "
                                 f"version {wanted['version']}")
        missing = [name for name in wanted["fields"] if name not in state.fields]
        if missing:
            raise AgentTaskError(f"the program's state has no field {', '.join(missing)}")
        identity = hashlib.sha256(f"{self._desktop.name}\n{state.program}".encode("utf-8")).hexdigest()
        return SemanticSnapshot(
            target_id=spec.target, identity_digest=identity, adapter_id=ADAPTER_ID, source=SOURCE,
            schema_version=f"{state.schema}:{state.version}", fields=tuple(
                (name, state.fields[name]) for name in wanted["fields"]),
            revision=2 * state.revision, consistency="sequence_checked", observation_id=uuid.uuid4().hex,
            started=started, finished=time.perf_counter())

    def _now(self) -> SemanticSnapshot:
        started = time.perf_counter()
        try:
            return self._snapshot(self._desktop.state(), started)
        except (BackgroundDesktopError, StatePageError) as error:
            raise AgentTaskError(str(error)) from error

    def observe(self) -> dict[str, Any]:
        """The program's state now; a program that no longer handles its messages is reported instead."""
        spec, view, _tools = self._opened()
        self._require_answer(view, _within(spec))
        return self._now().to_dict()

    # --- acting ------------------------------------------------------------

    def review(self, name: str, arguments: Mapping[str, Any], expected: SemanticSnapshot) -> None:
        """Refuse a step the observed state does not call for, before it counts as an attempt."""
        self._step(name, arguments).review(dict(expected.fields))

    def _step(self, name: str, arguments: Mapping[str, Any]) -> BoundStep:
        if name != STEP_TOOL or self._settings is None:
            raise AgentTaskError("command is outside this target's steps")
        return bind_step(self._settings["steps"], arguments, self._settings.get("control"))

    def perform(self, name: str, arguments: Mapping[str, Any]) -> NoReturn:
        """Refuse a step that does not say which state it was decided on."""
        raise AgentTaskError("steps require grounded dispatch")

    def perform_grounded(self, name: str, arguments: Mapping[str, Any], *,
                         expected: SemanticSnapshot, operation_id: str) -> SemanticReceipt:
        """Send one step if the program is still at ``expected``, and wait for the state it leads to."""
        spec, view, tools = self._opened()
        TaskPolicy(spec).check(name, arguments)
        step = self._step(name, arguments)
        deadline = time.monotonic() + _within(spec)
        self._require_answer(view, _within(spec))
        with self._desktop.watch_noninterference() as watch:
            before = self._now()
            if not before.same_state(expected):
                raise AgentObservationStale("the program's state changed before the step was sent")
            step.review(dict(before.fields))
            sent = self._written(step) if step.write else self._send(step, tools, deadline)
            after = self._reached(step, before, deadline)
        if watch.evidence.disturbed:
            raise AgentEffectUnknown(f"the user's desktop was disturbed: {watch.evidence.detail}")
        return SemanticReceipt(operation_id, "non_atomic", {
            "step": step.name, **sent, "revision": after.revision, "fields": dict(after.fields)})

    def _written(self, step: BoundStep) -> dict[str, Any]:
        """Put the step's command on the program's control page; one that is refused was not written at all."""
        contract = (self._settings or {})["control"]
        cancellation_checkpoint()
        try:
            told = self._desktop.control(step.write, self._launched, schema=contract["schema"],
                                         version=contract["version"])
        except (BackgroundDesktopError, ControlPageError) as error:
            raise AgentTaskError(f"step {step.name!r} was not written: {error}") from error
        return {"sent": 1, "command": told["revision"]}

    @staticmethod
    def _send(step: BoundStep, tools: Any, deadline: float) -> dict[str, Any]:
        for number, (tool, arguments) in enumerate(step.actions):
            cancellation_checkpoint()
            try:
                tools(tool, _bounded_wait(tool, arguments, deadline))
            except BackgroundDesktopError as error:
                raise AgentEffectUnknown(f"step {step.name!r} stopped at input {number + 1} of "
                                         f"{len(step.actions)}: {error}") from error
        return {"sent": len(step.actions)}

    def _reached(self, step: BoundStep, before: SemanticSnapshot, deadline: float) -> SemanticSnapshot:
        """The state the step leads to, published by the same process after the one it was sent at."""
        started = time.perf_counter()
        try:
            state = self._desktop.state(step.until, timeout=max(0.0, min(step.timeout, deadline - time.monotonic())))
            after = self._snapshot(state, started)
        except (BackgroundDesktopError, StatePageError, AgentTaskError) as error:
            raise AgentEffectUnknown(f"step {step.name!r} was sent, and its result was not seen: {error}") from error
        if (after.identity_digest != before.identity_digest or before.revision is None or after.revision is None
                or after.revision <= before.revision):
            raise AgentEffectUnknown(f"step {step.name!r} was sent, and another process answered")
        return after
