"""Mobile device matrix — run one action script across many devices.

Single-device Android (adb / uiautomator2) and iOS (WebDriverAgent) control
already exists. This module fans a single action list out across a list of
devices *in parallel*, giving each device its own isolated executor (so the
runtime variable scopes never collide between threads) and aggregating the
per-device pass/fail outcome.

Each mobile device also gets its own :class:`DeviceSession`, opened from an
explicit :class:`DeviceContext` and bound for the duration of that device's
run. An ``AC_android_*`` / ``AC_ios_*`` step that names no ``serial`` / ``url``
therefore reaches the device its worker is running, never a process-wide
default another worker could have set.

The workers run as part of the caller: under its identity (a stored user is
re-read on the worker, as for other delayed work), its command guards and its
cancellation, and inside its stoppable run. A stop or a cancellation ends the
devices still running and is raised to the caller instead of being recorded as
a device's failure.

The action list addresses the current device through a bound variable, e.g.
``${device.serial}`` / ``${device.url}``, so the same script targets every
device::

    run_on_devices(
        actions=[["AC_android_tap", {"x": 100, "y": 200,
                                      "serial": "${device.serial}"}]],
        devices=[{"platform": "android", "serial": "emulator-5554"},
                 {"platform": "android", "serial": "emulator-5556"}],
    )
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from je_auto_control.utils.exception.cancellation import cancellation_checkpoint
from je_auto_control.utils.exception.control_signals import raise_if_run_interrupted
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.executor.run_control import (
    ExecutionStopped, StopToken, bound_stop_token, checkpoint, current_stop_token, shield_depth,
)
from je_auto_control.utils.rbac.deferred import DeferredAuthorization
from je_auto_control.wrapper.device_context import (
    DeviceContext, DeviceError, DeviceSession, open_device, use_device,
)

if TYPE_CHECKING:
    from je_auto_control.utils.executor.action_executor import Executor


@dataclass
class DeviceResult:
    """Outcome of running the script against one device."""

    device_id: str
    platform: str
    success: bool
    duration_s: float = 0.0
    error: Optional[str] = None
    #: State of the spec's ``app_id`` after the run (``None`` when it names none).
    app_state: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MatrixReport:
    """Aggregated per-device outcomes."""

    results: List[DeviceResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.success)

    @property
    def failed(self) -> int:
        return self.total - self.passed

    @property
    def success(self) -> bool:
        return self.failed == 0 and self.total > 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "success": self.success,
            "results": [r.to_dict() for r in self.results],
        }


def _device_id(device: Dict[str, Any], index: int) -> str:
    return str(device.get("serial") or device.get("url") or f"device-{index}")


def _run_with_app(runner: Any, actions: List[Any], session: DeviceSession,
                  device: Dict[str, Any]) -> Optional[str]:
    """Run ``actions`` around the spec's app; returns the app's state afterwards.

    A spec with ``app_id`` gets the app launched and in front before the first
    step, and stopped afterwards whether the steps passed or not — a failed or
    cancelled run does not leave the app wherever the failure found it. Set
    ``"keep_app": true`` to leave it running.
    """
    app_id = device.get("app_id")
    if not app_id:
        runner.execute_action(actions, raise_on_error=True)
        return None
    from je_auto_control.wrapper.mobile_extensions import launch_app, stop_app, wait_for_app
    launch_app(session, str(app_id))
    try:
        wait_for_app(session, str(app_id), timeout_s=float(device.get("app_timeout_s", 15.0)))
        runner.execute_action(actions, raise_on_error=True)
    finally:
        if not device.get("keep_app") and session.connected:
            stop_app(session, str(app_id))
    return str(session.app_state(str(app_id)).value)


def _final_app_state(session: Optional[DeviceSession], device: Dict[str, Any]) -> Optional[str]:
    """The spec's app state after a failed run, when it can still be asked."""
    app_id = device.get("app_id")
    if session is None or not app_id or not session.connected:
        return None
    try:
        return str(session.app_state(str(app_id)).value)
    except DeviceError:
        return None


def _run_one_device(actions: List[Any], device: Dict[str, Any],
                    index: int, runner: "Executor",
                    authority: DeferredAuthorization) -> DeviceResult:
    """Run ``actions`` against a single device on its own executor, as the caller."""
    device_id = _device_id(device, index)
    platform = str(device.get("platform", ""))
    started = time.monotonic()
    session: Optional[DeviceSession] = None
    try:
        cancellation_checkpoint()
        checkpoint()
        app_state: Optional[str] = None
        # A pool thread starts outside the caller's scopes: without its
        # identity a privileged command in the list ran unchecked.
        with authority.context_scope():
            context = DeviceContext.from_spec(device)
            if context is None:
                # Not a mobile spec: nothing to bind, the list runs as written.
                runner.execute_action(actions, raise_on_error=True)
            else:
                session = open_device(context)
                with use_device(session):
                    app_state = _run_with_app(runner, actions, session, device)
        return DeviceResult(device_id, platform, True,
                            time.monotonic() - started, app_state=app_state)
    except ExecutionStopped:
        raise   # the caller's run was stopped: not an outcome of this device
    # The executor's own containment set: an ImageNotFoundException or a
    # KeyError on one device used to abort the whole matrix.
    except (AutoControlException, OSError, RuntimeError, ArithmeticError,
            AttributeError, TypeError, ValueError, LookupError) as error:
        raise_if_run_interrupted(error)
        return DeviceResult(device_id, platform, False,
                            time.monotonic() - started, repr(error),
                            app_state=_final_app_state(session, device))
    finally:
        if session is not None:
            session.close()


def _run_stoppable(token: Optional[StopToken], shield: int, actions: List[Any],
                   device: Dict[str, Any], index: int, runner: "Executor",
                   authority: DeferredAuthorization) -> DeviceResult:
    """:func:`_run_one_device` on a pool thread, as part of the caller's stoppable run."""
    with bound_stop_token(token, shield):
        return _run_one_device(actions, device, index, runner, authority)


def _runner_for(device: Dict[str, Any], var_name: str) -> "Executor":
    """An executor with the caller's commands and macros, and ``device`` as its variable."""
    from je_auto_control.utils.executor.child_executor import child_executor
    runner = child_executor()
    runner.variables.set(var_name, device)
    return runner


def run_on_devices(actions: List[Any],
                   devices: List[Dict[str, Any]],
                   max_parallel: int = 4,
                   var_name: str = "device") -> MatrixReport:
    """Run ``actions`` against every device in parallel; aggregate results.

    :param actions: an AC_* action list (may reference ``${device.*}``).
    :param devices: list of device specs (``platform`` + ``serial`` / ``url``).
    :param max_parallel: maximum concurrent device runs.
    :param var_name: variable each device spec is bound to during the run.
    """
    if not isinstance(devices, list) or not devices:
        raise ValueError("devices must be a non-empty list of device specs")
    if not isinstance(actions, list):
        raise ValueError("actions must be a list")
    bad = [index for index, device in enumerate(devices) if not isinstance(device, dict)]
    if bad:
        # Checked before any device runs: one string spec raised AttributeError
        # after earlier devices had run, and their results were lost.
        raise ValueError(f"device specs must be objects; not at index {bad}")
    workers = max(1, min(int(max_parallel), len(devices)))
    report = MatrixReport()
    # Captured here: a pool thread sees none of it unless it is handed over.
    authority = DeferredAuthorization.capture()
    token, shield = current_stop_token(), shield_depth()
    runners = [_runner_for(device, var_name) for device in devices]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(copy_context().run, _run_stoppable, token, shield,
                        actions, device, index, runners[index], authority)
            for index, device in enumerate(devices)
        ]
        report.results = [future.result() for future in futures]
    return report
