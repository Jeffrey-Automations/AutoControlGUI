"""The helper process of one ``background_desktop`` task: it opens the desktop and drives the program there."""
from __future__ import annotations

import sys
from typing import Any

from je_auto_control.utils.agent_runtime.background_desktop_target import BackgroundDesktopTarget
from je_auto_control.utils.agent_runtime.background_state_target import BackgroundStateTarget
from je_auto_control.utils.agent_runtime.errors import AgentTaskError
from je_auto_control.utils.agent_runtime.models import AgentTaskSpec
from je_auto_control.utils.agent_runtime.native_worker import NativeWorker
from je_auto_control.utils.agent_runtime.target_config import AgentTargetProfile, check_host_platform

#: The only requests this helper serves.
_OPERATIONS = frozenset({"bootstrap", "configure", "observe", "perform", "cleanup"})
#: How the host asks for the target that drives by steps.
STATE_ARGUMENT = "--state"
_NOTHING_HELD: dict[str, list[Any]] = {"keys": [], "buttons": []}


class BackgroundDesktopWorker(NativeWorker):
    """A native worker whose target is one program on a desktop of its own; it has no real input to release."""

    def __init__(self, source: Any, sink: Any, *, target: BackgroundDesktopTarget | None = None) -> None:
        self._program = target if target is not None else BackgroundDesktopTarget()
        super().__init__(source, sink, target=self._program)

    def _bootstrap(self) -> dict[str, Any]:
        return {**super()._bootstrap(), "background_desktop": 1}

    def _configure_scope(self, payload: dict[str, Any]) -> None:
        profile = AgentTargetProfile.from_dict(payload.get("profile", {}))
        spec = AgentTaskSpec.from_dict(payload["spec"])
        if (profile.kind != "background_desktop" or spec.target != profile.name
                or spec.options.get("target_profile") != {"name": profile.name, "digest": profile.digest}):
            raise AgentTaskError("background desktop profile does not match its managed task")
        profile.check(spec)
        check_host_platform(profile)
        self._program.bind(profile.to_dict()["settings"])
        super()._configure_scope(payload)

    def _dispatch(self, operation: str, payload: dict[str, Any]) -> Any:
        grounded = operation == "perform_grounded" and isinstance(self._program, BackgroundStateTarget)
        if operation not in _OPERATIONS and not grounded:
            raise AgentTaskError("operation is unavailable on a background desktop")
        return super()._dispatch(operation, payload)

    def _release_owned(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload != _NOTHING_HELD:
            raise AgentTaskError("a background desktop holds no keys or buttons to release")
        self._program.cleanup()
        return {"cleaned": True}

    def close(self) -> None:
        """End the program with the helper, whichever way its stream ended."""
        self._program.cleanup()
        super().close()


def main() -> None:
    """Run only when explicitly launched by its host; ``--state`` serves a program that publishes its state."""
    from je_auto_control.utils.agent_runtime.parent_watch import start_parent_watch
    start_parent_watch()
    target = BackgroundStateTarget() if sys.argv[1:] == [STATE_ARGUMENT] else BackgroundDesktopTarget()
    BackgroundDesktopWorker(sys.stdin.buffer, sys.stdout.buffer, target=target).run()


if __name__ == "__main__":
    main()
