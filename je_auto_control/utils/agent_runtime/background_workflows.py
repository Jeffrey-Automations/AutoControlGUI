"""Compile and run background-only workflows without foreground activation or desktop input."""
# pylint: disable=import-outside-toplevel  # reason: reuse workflow_specs helpers without an import cycle
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Mapping

from je_auto_control.utils.agent_runtime.errors import AgentTaskError
from je_auto_control.utils.agent_runtime.policy import TaskPolicy
from je_auto_control.utils.agent_runtime.workflow_values import transformed
from je_auto_control.utils.process_memory.background_ops import (
    BackgroundCommand, BackgroundOperationSession, CompletionQuery, StateQuery,
    VerificationOutcome,
)

FORBIDDEN_BACKGROUND_TOOLS = frozenset({
    "AC_focus_window",
    "AC_snap_window",
    "AC_workflow_open",
    "AC_workflow_control",
    "AC_workflow_wait",
})
_FORBIDDEN_CONFIG_KEYS = ("apps", "window_title", "source_app", "destination_app", "windows", "position")


def background_options(config: dict[str, Any]) -> dict[str, Any]:
    """Refuse desktop-app or window-focus fields in a background-only workflow draft."""
    for key in _FORBIDDEN_CONFIG_KEYS:
        if config.get(key):
            raise AgentTaskError(f"background workflow cannot use foreground setting: {key}")
    target = config.get("target")
    if target == "local-desktop":
        raise AgentTaskError("background workflow cannot target local-desktop")
    return {"backend": "background", "background_only": True, "require_noninterference": True}


def background_default_target(workflow: str) -> str:
    """Return the default non-desktop target name for a background workflow."""
    if workflow == "download_archive":
        return "local-files"
    if workflow == "workspace":
        return "background-service"
    return "background-fixture"


def background_workflow(workflow: str, config: dict[str, Any], policy: TaskPolicy) -> dict[str, Any]:
    """Compile one of the four workflows into strictly background-only actions."""
    if workflow == "download_archive":
        return _downloads(config, policy)
    if workflow == "batch_form":
        return _forms(config, policy)
    if workflow == "transfer":
        return _transfer(config)
    if workflow == "workspace":
        return _workspace(config, policy)
    raise AgentTaskError("unknown background workflow")


def validate_background_actions(actions: tuple[Mapping[str, Any], ...]) -> None:
    """Reject any foreground or desktop-input action inside a background workflow."""
    for action in actions:
        if action.get("tool") in FORBIDDEN_BACKGROUND_TOOLS:
            raise AgentTaskError(f"background workflow forbids desktop tool: {action.get('tool')}")


def _action(tool: str, arguments: dict[str, Any], expected: Any = None) -> dict[str, Any]:
    result: dict[str, Any] = {"tool": tool, "arguments": arguments}
    if expected is not None:
        result["expect_result"] = expected
    return result


def _downloads(config: dict[str, Any], policy: TaskPolicy) -> dict[str, Any]:
    from je_auto_control.utils.agent_runtime.workflow_specs import _downloads as compile_downloads
    compiled = compile_downloads(config, policy)
    options = dict(compiled.get("options", {}))
    options.update(background_options(config))
    compiled["options"] = options
    return compiled


def _forms(config: dict[str, Any], policy: TaskPolicy) -> dict[str, Any]:
    from je_auto_control.utils.agent_runtime.workflow_specs import _items, _rows
    rows, fields = _rows(config, policy), _items(config, "fields")
    if len(rows) > 500:
        raise AgentTaskError("background batch_form requires at most 500 rows")
    actions: list[dict[str, Any]] = []
    last_values: dict[str, Any] = {}
    for index, row in enumerate(rows):
        values = _extract_row_fields(row, fields)
        last_values = values
        action = _action("AC_fixture_set_state", values)
        action["row"] = str(index + 1)
        action["side_effect"] = "submit"
        actions.append(action)
    criteria = [
        {"kind": "actions_complete"},
        {"kind": "semantic", "tool": "AC_fixture_set_state", "fields": last_values},
    ]
    return {"actions": actions, "success_criteria": criteria}


def _extract_row_fields(row: Mapping[str, Any], fields: list[dict[str, Any]]) -> dict[str, Any]:
    allowed_keys = {"column", "field", "transform", "type"}
    values: dict[str, Any] = {}
    for mapping in fields:
        if set(mapping) - allowed_keys or not mapping.get("field") or mapping.get("column") not in row:
            raise AgentTaskError("background form field requires column and target field name")
        raw = row[mapping["column"]]
        if raw is None:
            raise AgentTaskError("background form column is missing a value")
        text = transformed(str(raw), mapping.get("transform", "identity"))
        values[str(mapping["field"])] = _coerce_field(text, mapping.get("type", "str"))
    return values


def _coerce_field(text: str, field_type: str) -> Any:
    if field_type == "str":
        return text
    if field_type == "int":
        return int(text)
    raise AgentTaskError("background field type must be str or int")


def _transfer(config: dict[str, Any]) -> dict[str, Any]:
    from je_auto_control.utils.agent_runtime.workflow_specs import _items
    fields = _items(config, "fields")
    source_values = config.get("source_values")
    if not isinstance(source_values, Mapping) or not source_values:
        raise AgentTaskError("background transfer requires bounded source_values")
    payload: dict[str, Any] = {}
    for item in fields:
        if set(item) - {"source", "destination", "transform", "type"}:
            raise AgentTaskError("background transfer field contains unreviewed keys")
        source_key = str(item.get("source", ""))
        dest_key = str(item.get("destination", ""))
        if not source_key or not dest_key or source_key not in source_values:
            raise AgentTaskError("background transfer field missing source or destination")
        value = transformed(str(source_values[source_key]), item.get("transform", "identity"))
        payload[dest_key] = _coerce_field(value, item.get("type", "str"))
    action = _action("AC_fixture_set_state", payload)
    action["row"] = "transfer"
    action["side_effect"] = "submit"
    criteria = [
        {"kind": "actions_complete"},
        {"kind": "semantic", "tool": "AC_fixture_set_state", "fields": payload},
    ]
    return {"actions": [action], "success_criteria": criteria}


def _workspace(config: dict[str, Any], policy: TaskPolicy) -> dict[str, Any]:
    from je_auto_control.utils.agent_runtime.workflow_specs import _items
    services = _items(config, "services")
    approved_docs = [policy.path(doc) for doc in config.get("documents", [])]
    actions: list[dict[str, Any]] = []
    final_expected: dict[str, Any] = {}
    final_tool = "AC_service_start"
    for entry in services:
        if set(entry) - {"action", "expected_state"} or entry.get("action") not in {"start", "stop"}:
            raise AgentTaskError("background workspace service entry must specify start or stop")
        action_name = entry["action"]
        tool = "AC_service_start" if action_name == "start" else "AC_service_stop"
        expected = entry.get("expected_state", "running" if action_name == "start" else "stopped")
        if expected not in {"running", "stopped"}:
            raise AgentTaskError("background workspace service expected_state must be running or stopped")
        actions.append(_action(tool, {}))
        final_tool = tool
        final_expected = {"service_state": expected}
    options = {**background_options(config), "workflow": "workspace", "approved_documents": approved_docs}
    criteria = [
        {"kind": "actions_complete"},
        {"kind": "semantic", "tool": final_tool, "fields": final_expected},
    ]
    return {"actions": actions, "options": options, "success_criteria": criteria}


def run_background_batch_form(
    session: BackgroundOperationSession,
    target_id: str,
    rows: list[Mapping[str, Any]],
    *,
    operation_prefix: str = "batch",
    checkpoint: Callable[[], None] = lambda: None,
) -> list[VerificationOutcome]:
    """Apply rows sequentially with grounded observe -> CAS update -> independent readback."""
    outcomes: list[VerificationOutcome] = []
    for index, row_fields in enumerate(rows, start=1):
        checkpoint()
        keys = tuple(row_fields.keys())
        observed = session.observe(StateQuery(target_id, keys), checkpoint=checkpoint)
        command = BackgroundCommand(
            target_id=target_id,
            operation_id=f"{operation_prefix}-{index}",
            action="set_fields",
            arguments={"fields": dict(row_fields)},
        )
        receipt = session.perform(command, expected=observed.ref, checkpoint=checkpoint)
        outcome = session.verify(
            receipt,
            CompletionQuery(target_id, dict(row_fields), min_revision=observed.ref.revision + 1),
            checkpoint=checkpoint,
        )
        outcomes.append(outcome)
        if not outcome.verified:
            break
    return outcomes


def run_background_transfer(
    session: BackgroundOperationSession,
    source_target: str,
    destination_target: str,
    field_map: tuple[tuple[str, str, str], ...],
    *,
    operation_id: str = "transfer-1",
    checkpoint: Callable[[], None] = lambda: None,
) -> VerificationOutcome:
    """Read source background target, transform via allow-list, commit to destination, and verify."""
    checkpoint()
    source_fields = tuple(src for src, _, _ in field_map)
    dest_fields = tuple(dst for _, dst, _ in field_map)
    source_obs = session.observe(StateQuery(source_target, source_fields), checkpoint=checkpoint)
    dest_obs = session.observe(StateQuery(destination_target, dest_fields), checkpoint=checkpoint)
    transferred = {
        dst: transformed(str(source_obs.fields[src]), transform)
        for src, dst, transform in field_map
    }
    command = BackgroundCommand(
        target_id=destination_target,
        operation_id=operation_id,
        action="set_fields",
        arguments={"fields": transferred},
    )
    receipt = session.perform(command, expected=dest_obs.ref, checkpoint=checkpoint)
    return session.verify(
        receipt,
        CompletionQuery(destination_target, transferred, min_revision=dest_obs.ref.revision + 1),
        checkpoint=checkpoint,
    )


def verify_rooted_documents(root: Path, relative_paths: tuple[str, ...]) -> list[str]:
    """Confirm approved workspace documents exist inside root without launching GUI windows."""
    resolved_root = Path(root).resolve(strict=True)
    verified: list[str] = []
    for rel in relative_paths:
        candidate = (resolved_root / rel).resolve(strict=True)
        candidate.relative_to(resolved_root)
        if not candidate.is_file():
            raise AgentTaskError("workspace document is not a regular file")
        verified.append(candidate.relative_to(resolved_root).as_posix())
    return verified
