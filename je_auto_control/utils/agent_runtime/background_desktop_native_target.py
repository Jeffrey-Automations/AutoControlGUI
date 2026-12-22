"""The host's side of a ``background_desktop`` target: one helper process, and a lock of its own.

The user's own desktop is not a resource of these tasks, so its input lock is not taken: as many can run at
once as there are profiles and room on the machine, beside one task on the user's desktop.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from je_auto_control.utils.agent_runtime.errors import AgentControlBusy, AgentTaskError
from je_auto_control.utils.agent_runtime.native_target import NativeDesktopTarget
from je_auto_control.utils.agent_runtime.owned_channel_factory import HelperChannel
from je_auto_control.utils.agent_runtime.target_config import AgentTargetProfile
from je_auto_control.utils.background_desktop._slots import slot_free
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: How long the helper is given to close the desktop itself before its process, and so the program, is ended.
_CLOSE_S = 8.0


class NativeBackgroundDesktopTarget(NativeDesktopTarget):
    """Starts the helper that opens the desktop; it neither watches nor releases the user's input."""

    _worker_module = "je_auto_control.utils.agent_runtime.background_desktop_worker"

    def __init__(self, profile: AgentTargetProfile) -> None:
        if profile.kind != "background_desktop":
            raise AgentTaskError("background desktop adapter requires a background desktop profile")
        folder = Path.home() / ".je_auto_control" / "input_ownership"
        super().__init__(resource_path=folder / f"background-desktop-{profile.digest}.lock",
                         recovery_probe=lambda: None, profile=profile.to_dict())

    def _ensure(self) -> HelperChannel:
        if (self._channel is None or self._channel.retired) and not slot_free():
            # a queued task keeps its turn and is tried again, without starting a helper to find out
            raise AgentControlBusy("as many background desktops are open on this machine as it allows")
        return super()._ensure()

    def _supports_bootstrap(self, reply: Any) -> bool:
        return super()._supports_bootstrap(reply) and reply.get("background_desktop") == 1

    def _input(self, event: dict[str, Any], *, cleanup: bool = False) -> None:
        raise AgentTaskError("background desktop helpers cannot send desktop input")

    def grounding(self, observation: Mapping[str, Any]) -> dict[str, Any]:
        """What an action is held to: the program's windows and controls, not the pixels of a picture.

        Nobody but this task drives the program, and a blinking caret is not a reason to look again.
        """
        return {key: value for key, value in observation.items() if key != "image"}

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
