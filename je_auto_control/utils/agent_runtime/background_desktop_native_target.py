"""The host's side of the ``background_desktop`` targets: one helper process, and a lock of its own.

The user's own desktop is not a resource of these tasks, so its input lock is not taken: as many can run at
once as there are profiles and room on the machine, beside one task on the user's desktop.
"""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Mapping

from je_auto_control.utils.agent_runtime.background_desktop_steps import bind_step
from je_auto_control.utils.agent_runtime.errors import AgentControlBusy, AgentTaskError
from je_auto_control.utils.agent_runtime.models import thaw
from je_auto_control.utils.agent_runtime.native_target import NativeDesktopTarget
from je_auto_control.utils.agent_runtime.owned_channel_factory import HelperChannel
from je_auto_control.utils.agent_runtime.semantic_native_target import NativeSemanticTarget
from je_auto_control.utils.agent_runtime.semantic_target import SemanticSnapshot
from je_auto_control.utils.agent_runtime.target_config import AgentTargetProfile
from je_auto_control.utils.background_desktop._slots import slot_free
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: How long the helper is given to close the desktop itself before its process, and so the program, is ended.
_CLOSE_S = 8.0
_WORKER = "je_auto_control.utils.agent_runtime.background_desktop_worker"


def _lock_path(profile: AgentTargetProfile, state: bool) -> Path:
    if profile.kind != "background_desktop" or ("state" in profile.settings) != state:
        raise AgentTaskError("background desktop adapter requires a background desktop profile of its own kind")
    return Path.home() / ".je_auto_control" / "input_ownership" / f"background-desktop-{profile.digest}.lock"


class _OwnDesktopHost(NativeDesktopTarget):
    """What both kinds of target share: the helper opens a desktop, and closing it is all there is to undo."""

    def _ensure(self) -> HelperChannel:
        if (self._channel is None or self._channel.retired) and not slot_free():
            # a queued task keeps its turn and is tried again, without starting a helper to find out
            raise AgentControlBusy("as many background desktops are open on this machine as it allows")
        return super()._ensure()

    def _supports_bootstrap(self, reply: Any) -> bool:
        return super()._supports_bootstrap(reply) and reply.get("background_desktop") == 1

    def _input(self, event: dict[str, Any], *, cleanup: bool = False) -> None:
        raise AgentTaskError("background desktop helpers cannot send desktop input")

    def _settle_helper(self, channel: HelperChannel | None) -> None:
        """Ask the helper to close the desktop; one that cannot is ended by the caller, and its program with it."""
        if channel is None or channel.retired:
            return
        try:
            channel.request("cleanup", self._ledger.snapshot(), timeout=_CLOSE_S, check=lambda: None,
                            on_event=self._input)
        except AgentTaskError as error:
            autocontrol_logger.warning("a background desktop helper did not close its desktop: %s", error)

    def probe(self) -> dict[str, str]:
        """Nothing is started to answer a question about dependencies."""
        return {"status": "not_supported", "native_evidence": "not_recorded"}


class NativeBackgroundDesktopTarget(_OwnDesktopHost):
    """Starts the helper that opens the desktop; it neither watches nor releases the user's input."""

    _worker_module = _WORKER

    def __init__(self, profile: AgentTargetProfile) -> None:
        super().__init__(resource_path=_lock_path(profile, False), recovery_probe=lambda: None,
                         profile=profile.to_dict())

    def grounding(self, observation: Mapping[str, Any]) -> dict[str, Any]:
        """What an action is held to: the program's windows and controls, not the pixels of a picture.

        Nobody but this task drives the program, and a blinking caret is not a reason to look again. Nor are
        the fields a probe reads: they have no revision that could say what changed.
        """
        return {key: value for key, value in observation.items() if key not in {"image", "program_fields"}}


class NativeBackgroundStateTarget(_OwnDesktopHost, NativeSemanticTarget):
    """The same for a program that publishes its state: its tasks run the profile's steps, and read it back."""

    def __init__(self, profile: AgentTargetProfile) -> None:
        super().__init__(argv=(sys.executable, "-u", "-m", _WORKER, "--state"),
                         resource_path=_lock_path(profile, True), profile=profile.to_dict())
        settings = thaw(profile.settings)
        self.steps: dict[str, Any] = settings["steps"]
        self.control: dict[str, Any] | None = settings.get("control")

    def review(self, _name: str, arguments: Mapping[str, Any], expected: SemanticSnapshot) -> None:
        """Refuse a step the observed state does not call for, before it counts as an attempt."""
        bind_step(self.steps, arguments, self.control).review(dict(expected.fields))

    def cleanup(self) -> None:
        """Close the desktop with the helper; ending the helper ends the program whatever it answers."""
        NativeDesktopTarget.cleanup(self)
