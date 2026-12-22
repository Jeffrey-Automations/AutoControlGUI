"""Private native helper entry point; stdout is a bounded owner-only JSON protocol."""
from __future__ import annotations

import json
import sys
import threading
from contextlib import AbstractContextManager, ExitStack
from typing import Any

from je_auto_control.utils.agent_runtime.errors import AgentTaskError
from je_auto_control.utils.agent_runtime.native_errors import error_reply
from je_auto_control.utils.agent_runtime.browser_target import BrowserTarget
from je_auto_control.utils.agent_runtime.browser_retirement import refuse_browser_tool
from je_auto_control.utils.agent_runtime.models import AgentTaskSpec, thaw
from je_auto_control.utils.agent_runtime.policy import TaskPolicy, durable_payload
from je_auto_control.utils.agent_runtime.targets import DesktopTarget
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.executor.dispatch import command_guard
from je_auto_control.utils.rbac.authorization import AuthorizationContext, authorization_scope
from je_auto_control.utils.rbac.deferred import DeferredAuthorization
from je_auto_control.utils.script_vars.execution import execution_scope
from je_auto_control.wrapper._input_observer import input_observer
from je_auto_control.utils.agent_runtime.context import (
    TaskOperation, authorization_key, operation_scope,
)
from je_auto_control.utils.agent_runtime.presence_frames import presence_body
from je_auto_control.utils.agent_runtime.presence_reader import PresenceReader
from je_auto_control.utils.agent_runtime.presence_endpoint_wire import endpoint_from_wire, endpoint_to_wire
from je_auto_control.utils.agent_runtime.observation_report import REPORT_VERSION
from je_auto_control.utils.agent_runtime.semantic_target import SemanticTarget
from je_auto_control.utils.agent_runtime.service_target import ServiceTarget
from je_auto_control.utils.agent_runtime.target_dispatch import observe as observe_target
from je_auto_control.utils.agent_runtime.service_worker import service_bootstrap, configure_service, perform_service
from je_auto_control.utils.agent_runtime.semantic_worker import (
    managed_semantic_scope, perform_grounded, require_empty_cleanup, refuse_cleanup_command, refuse_input,
)

_LIMIT = 1_100_000
_OBSERVED_OPERATIONS = {"perform_service": perform_service, "perform_grounded": perform_grounded}


class NativeWorker:
    """Only the owning process can configure this helper or acknowledge its input."""

    def __init__(self, source: Any, sink: Any, *, target: Any = None) -> None:
        self._source, self._sink = source, sink
        self._target: Any = target if target is not None else DesktopTarget()
        self._custom_target = target is not None
        self._profile_kind = ""
        self._profile_settings: Any = {}
        self._spec: AgentTaskSpec | None = None
        self._owner: AuthorizationContext | None = None
        self._request_id = ""
        self._cleanup = False
        self._activity: Any = None
        self._control_event = threading.Event()
        self._sink_lock = threading.Lock()
        self._presence_binding: dict[str, Any] | None = None
        self._presence_endpoint: Any = None
        self._notice_stop = threading.Event()
        self._notice_thread: threading.Thread | None = None

    @property
    def _browser_readonly(self) -> bool:
        return isinstance(self._target, BrowserTarget) and self._target.input_retired

    def _reply(self, payload: dict[str, Any]) -> None:
        packet = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
        if len(packet) > _LIMIT:
            raise AgentTaskError("native response is too large")
        with self._sink_lock:
            self._sink.write(packet)
            self._sink.flush()

    def _physical_takeover(self) -> None:
        while not self._notice_stop.is_set():
            if self._control_event.wait(0.05):
                self._reply({"control": "physical_input"})
                return

    def _validate_input(self, event: dict[str, Any]) -> None:
        """Recheck live permission; cleanup may acknowledge owned release boundaries only."""
        if isinstance(self._target, (SemanticTarget, ServiceTarget)):
            raise AgentTaskError("semantic helpers cannot emit desktop input")
        if self._cleanup:
            if event.get("kind") not in {"key_release", "key_released", "mouse_release", "mouse_released"}:
                raise AgentTaskError("native cleanup permits owned release events only")
            return
        self._check_activity()
        self._target.validate_input(event)

    def _input(self, event: dict[str, Any]) -> None:
        if self._browser_readonly:
            raise AgentTaskError("read-only browser cannot acknowledge native input")
        self._validate_input(event)
        if not self._cleanup and event.get("move_before_press"):
            if event.get("kind") != "mouse_press":
                raise AgentTaskError("only a mouse press may request pointer preparation")
            self._target.prepare_input(event)
            self._validate_input(event)
        self._reply({"id": self._request_id, "event": event})
        line = self._source.readline(_LIMIT + 1)
        if not line or len(line) > _LIMIT:
            raise AgentTaskError("native input was not acknowledged by its owner")
        acknowledgement = json.loads(line)
        if (not isinstance(acknowledgement, dict) or set(acknowledgement) != {"ack"}
                or acknowledgement["ack"] is not True):
            raise AgentTaskError("native input was not acknowledged by its owner")
        self._validate_input(event)

    def run(self) -> None:
        """Serve one serial stream; native exceptions remain confined to this owned process."""
        try:
            self._serve()
        finally:
            self.close()

    def _serve(self) -> None:
        while True:
            line = self._source.readline(_LIMIT + 1)
            if not line:
                return
            if len(line) > _LIMIT or not line.endswith(b"\n"):
                return
            request = json.loads(line)
            self._request_id = str(request.get("id", ""))
            try:
                result = self._dispatch(request["operation"], request["payload"])
                self._reply({"id": self._request_id, "result": durable_payload(result)})
            except (AutoControlException, OSError, RuntimeError, TypeError, ValueError, LookupError) as error:
                self._reply(durable_payload(error_reply(self._request_id, error)))
            except Exception as error:              # nobody expects it, so the helper ends, but not without a word
                self._reply(durable_payload(error_reply(self._request_id, error)))
                raise

    def _dispatch(self, operation: str, payload: dict[str, Any]) -> Any:
        if self._browser_readonly:
            with input_observer(self._input):
                return self._dispatch_browser_readonly(operation, payload)
        if operation == "retire_browser":
            return self._retire_browser(payload)
        if operation == "bootstrap":
            return self._bootstrap()
        if operation == "cleanup":
            return self._release_owned(payload)
        if operation == "probe_browser":
            return self._probe_browser(payload)
        if operation == "configure":
            self._configure_scope(payload)
        return self._scoped_operation(operation, payload)

    def _bootstrap(self) -> dict[str, Any]:
        """Advertise optional retirement only on the built-in original configured browser worker."""
        result: dict[str, Any] = {"protocol": 1}
        if isinstance(self._target, ServiceTarget):
            result["service"] = service_bootstrap(self._target)
        if isinstance(self._target, SemanticTarget):
            result["semantic"] = 1
            if self._target.observation_sources:
                result["semantic_report"] = REPORT_VERSION
                result["semantic_sources"] = list(self._target.observation_sources)
                result["semantic_fields"] = sorted(self._target.observation_fields)
        # pylint: disable-next=unidiomatic-typecheck  # reason: read-only/custom worker subclasses cannot claim this API
        if type(self) is NativeWorker and self._profile_kind == "browser" and isinstance(self._target, BrowserTarget):
            result["browser_readonly"] = 1
        return result

    def _scoped_operation(self, operation: str, payload: dict[str, Any]) -> Any:
        if self._spec is None:
            raise AgentTaskError("native worker must be configured by its owner")
        definition = self._target.readonly_spec if self._browser_readonly else self._spec
        request: TaskOperation | None = None
        semantic = isinstance(self._target, (SemanticTarget, ServiceTarget))
        with ExitStack() as stack:
            authority = DeferredAuthorization(self._owner).scope() if self._browser_readonly else (
                authorization_scope(self._owner))
            stack.enter_context(authority)
            policy = TaskPolicy(definition)
            stack.enter_context(command_guard(
                lambda name, arguments: self._guard(policy, name, arguments, request, semantic)))
            stack.enter_context(execution_scope(dict(definition.inputs)))
            stack.enter_context(input_observer(refuse_input if semantic else self._input))
            scope = (self._semantic_scope(definition) if semantic else
                     operation_scope(TaskOperation(definition, self._check_activity, self._owner)))
            request = stack.enter_context(scope)
            return self._operation(operation, payload)

    def _semantic_scope(self, definition: AgentTaskSpec) -> AbstractContextManager[TaskOperation]:
        owner, target, kind = self._owner, self._target, self._profile_kind

        def validate() -> None:
            if (self._spec is not definition or self._target is not target or self._profile_kind != kind
                    or authorization_key(self._owner) != authorization_key(owner)):
                raise AgentTaskError("semantic worker configuration changed")

        def check() -> None:
            validate()
            self._check_activity()
            validate()

        return managed_semantic_scope(definition, owner, check)

    def _retire_browser(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload != {} or self._profile_kind != "browser" or self._spec is None:
            raise AgentTaskError("browser retirement requires the configured original scope")
        with command_guard(refuse_browser_tool), input_observer(self._input):
            if not self._target.can_freeze_readonly:
                return {"supported": False}
            return self._target.freeze_readonly()

    def _dispatch_browser_readonly(self, operation: str, payload: dict[str, Any]) -> Any:
        if operation == "cleanup":
            return self._cleanup_browser_readonly(payload)
        _readonly_browser_payload(operation, payload)
        with command_guard(refuse_browser_tool):
            proof = self._target.readonly_capabilities()
            if operation in {"readonly_capabilities", "retire_browser"}:
                return proof
            if operation == "bind_browser_reader":
                return self._target.bind_readonly(payload["spec"], validate=TaskPolicy)
        return self._scoped_operation(operation, payload)

    def _cleanup_browser_readonly(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload != {"keys": [], "buttons": []}:
            raise AgentTaskError("read-only browser cleanup cannot inject input")
        with command_guard(refuse_browser_tool), input_observer(self._input):
            self._target.cleanup()
        return {"cleaned": True}

    def _probe_browser(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self._spec is not None or not isinstance(payload, dict) or set(payload) != {"transfer"}:
            raise AgentTaskError("dependency probing requires an unconfigured owned helper")
        # pylint: disable-next=import-outside-toplevel  # reason: only an explicit unconfigured probe loads this seam
        from je_auto_control.utils.agent_runtime.browser_environment import inspect_browser_dependencies
        return inspect_browser_dependencies(payload["transfer"])

    def _configure_scope(self, payload: dict[str, Any]) -> None:
        if isinstance(self._target, ServiceTarget):
            configure_service(self._target, payload)
        spec = AgentTaskSpec.from_dict(payload["spec"])
        owner = AuthorizationContext(**payload["owner"]) if payload.get("owner") else None
        self._check_semantic_pin(spec, owner)
        self._check_presence_pin(spec, owner, payload)
        self._spec, self._owner = spec, owner
        self._configure_profile(payload)
        if not self._custom_target and (self._spec.target == "local-files" or self._profile_kind == "files"):
            from je_auto_control.utils.agent_runtime.file_target import FileTarget
            self._target = FileTarget()
        if not self._custom_target and self._profile_kind == "browser":
            if not isinstance(self._target, BrowserTarget):
                self._target = BrowserTarget(target_id=spec.target,
                                             semantic_fields=self._profile_settings.get("semantic_fields"))
        self._configure_presence(payload)

    def _check_semantic_pin(self, spec: AgentTaskSpec, owner: AuthorizationContext | None) -> None:
        if isinstance(self._target, (SemanticTarget, ServiceTarget)) and self._spec is not None and (
                spec != self._spec or authorization_key(owner) != authorization_key(self._owner)):
            raise AgentTaskError("semantic worker configuration is pinned")

    def _check_presence_pin(self, spec: AgentTaskSpec, owner: AuthorizationContext | None,
                            payload: dict[str, Any]) -> None:
        if self._presence_binding is not None and (spec != self._spec or owner != self._owner
                                                  or payload.get('presence') != self._presence_binding
                                                  or payload.get('presence_endpoint') != (
                                                      endpoint_to_wire(self._presence_endpoint)
                                                      if self._presence_endpoint is not None else None)):
            raise AgentTaskError('configured desktop presence cannot change capability or owner scope')

    def _configure_presence(self, payload: dict[str, Any]) -> None:
        if self._requires_presence():
            binding = payload.get('presence')
            if not isinstance(binding, dict):
                raise AgentTaskError('standard desktop worker requires a host presence binding')
            endpoint = (endpoint_from_wire(payload['presence_endpoint'])
                        if 'presence_endpoint' in payload else None)
            self._presence_binding = presence_body('check', binding)
            self._presence_endpoint = endpoint

    def _requires_presence(self) -> bool:
        return (not self._custom_target and self._spec is not None and self._spec.target != 'local-files'
                and self._profile_kind not in {'files', 'browser'})

    def _configure_profile(self, payload: dict[str, Any]) -> None:
        if "profile" not in payload:
            return
        from je_auto_control.utils.agent_runtime.target_config import AgentTargetProfile, check_host_platform
        profile = AgentTargetProfile.from_dict(payload["profile"])
        if self._spec is None or self._spec.target != profile.name:
            raise AgentTaskError("native target profile does not match its managed resource")
        profile.check(self._spec)
        check_host_platform(profile)
        pin = {"name": profile.name, "digest": profile.digest}
        if self._spec.options.get("target_profile") != pin:
            raise AgentTaskError("native target profile pin is invalid")
        self._profile_kind = profile.kind
        self._profile_settings = thaw(profile.settings)

    def _check_activity(self) -> None:
        if self._activity is not None:
            self._activity.check()

    def _guard(self, policy: TaskPolicy, name: str, arguments: Any,
               request: TaskOperation | None = None, semantic: bool = False) -> None:
        if self._browser_readonly and name != "AC_browser_read":
            raise AgentTaskError("read-only browser cannot dispatch tools")
        if semantic:
            if request is None:
                raise AgentTaskError("semantic command requires a managed worker scope")
            request.checkpoint()
        else:
            self._check_activity()
        policy.check(name, arguments)

    def _operation(self, operation: str, payload: dict[str, Any]) -> Any:
        if operation == "configure":
            if self._spec is None:
                raise AgentTaskError("native worker has no configured scope")
            self._ready_activity()
            ready, reason = self._target.ready(self._spec)
            return {"ready": ready, "reason": reason}
        if operation == "observe":
            return observe_target(self._target)
        if operation in _OBSERVED_OPERATIONS:
            return _OBSERVED_OPERATIONS[operation](self._target, payload)
        if operation == "perform":
            if isinstance(self._target, (SemanticTarget, ServiceTarget)):
                raise AgentTaskError("semantic commands require grounded dispatch")
            return self._target.perform(payload["tool"], payload["arguments"])
        if operation == "verify_browser":
            if self._profile_kind != "browser" and not self._custom_target:
                raise AgentTaskError("browser verification is unavailable on this target")
            return self._target.verify_browser(payload["clause"])
        raise AgentTaskError("unknown native worker operation")

    def _ready_activity(self) -> None:
        if not self._requires_presence():
            return
        if self._activity is None:
            if self._presence_binding is None:
                raise AgentTaskError('standard desktop worker has no host presence binding')
            options = ({'endpoint': endpoint_to_wire(self._presence_endpoint)}
                       if self._presence_endpoint is not None else {})
            self._activity = PresenceReader(self._presence_binding, self._control_event.set, **options)
            self._notice_thread = threading.Thread(target=self._physical_takeover,
                                                   name='AgentPresenceNotice', daemon=True)
            try:
                self._notice_thread.start()
            except (RuntimeError, OSError) as error:
                self.close()
                raise AgentTaskError('physical presence notice thread could not start') from error
        self._activity.ready()

    def close(self) -> None:
        """Guard semantic resource retirement, then release presence readers and notices."""
        if isinstance(self._target, (SemanticTarget, ServiceTarget)):
            with input_observer(refuse_input), command_guard(refuse_cleanup_command):
                self._target.cleanup()
        if self._presence_binding is None:
            return
        self._notice_stop.set()
        if self._activity is not None:
            self._activity.close()
        if self._notice_thread is not None and self._notice_thread.ident is not None:
            self._notice_thread.join(timeout=0.25)
            if self._notice_thread.is_alive():
                raise AgentTaskError('physical presence notice has not retired; owned helper must retire')

    @staticmethod
    def _release_key(key: dict[str, Any]) -> None:
        from je_auto_control.wrapper.auto_control_keyboard import release_keyboard_key, _release_unicode_unit
        if key.get('unicode'):
            _release_unicode_unit(key['keycode'])
        else:
            release_keyboard_key(key['keycode'], key['is_shift'], skip_record=True)

    def _release_owned(self, payload: dict[str, Any]) -> dict[str, Any]:
        if isinstance(self._target, (SemanticTarget, ServiceTarget)):
            require_empty_cleanup(payload)
            self.close()
            return {"cleaned": True}
        from je_auto_control.wrapper.auto_control_mouse import release_mouse
        if set(payload) != {"keys", "buttons"}:
            raise AgentTaskError("cleanup payload is invalid")
        failures = []
        self._cleanup = True
        try:
            with input_observer(self._input):
                for key in reversed(payload["keys"]):
                    try:
                        self._release_key(key)
                    except AutoControlException as error:
                        failures.append(type(error).__name__)
                for button in reversed(payload["buttons"]):
                    try:
                        release_mouse(button["keycode"], button["x"], button["y"])
                    except AutoControlException as error:
                        failures.append(type(error).__name__)
        finally:
            self._cleanup = False
        if failures:
            raise AgentTaskError("owned native input cleanup is incomplete")
        self._target.cleanup()
        self.close()
        return {"cleaned": True}


def _readonly_browser_payload(operation: str, payload: Any) -> None:
    fields = {"observe": set(), "verify_browser": {"clause"}, "bind_browser_reader": {"spec"},
              "readonly_capabilities": set(), "retire_browser": set()}
    if operation not in fields or not isinstance(payload, dict) or set(payload) != fields[operation]:
        raise AgentTaskError("read-only browser refuses executable or reconfiguration operations")


def main() -> None:
    """Run only when explicitly launched by a host-owned NativeDesktopTarget."""
    from je_auto_control.utils.agent_runtime.parent_watch import start_parent_watch
    start_parent_watch()
    NativeWorker(sys.stdin.buffer, sys.stdout.buffer).run()


if __name__ == "__main__":
    main()
