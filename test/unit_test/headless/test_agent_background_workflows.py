"""Headless verification of M5 background-only workflows and fault scenarios."""
from __future__ import annotations

import json

import pytest

from je_auto_control.utils.agent_runtime.background_workflows import (
    FORBIDDEN_BACKGROUND_TOOLS, run_background_batch_form, run_background_transfer,
    verify_rooted_documents,
)
from je_auto_control.utils.agent_runtime.errors import AgentTaskError
from je_auto_control.utils.agent_runtime.workflow_specs import draft_agent_workflow
from je_auto_control.utils.exception.control_signals import OperationCancelledError
from je_auto_control.utils.process_memory.background_ops import (
    BackgroundCommand, BackgroundDocumentAdapter, BackgroundOperationSession,
    CompletionQuery, DesktopNoninterferenceMonitor, DesktopSample, StateQuery,
)


def _undisturbed_monitor() -> DesktopNoninterferenceMonitor:
    sample = DesktopSample(10, 500, 100, 200, 999)
    return DesktopNoninterferenceMonitor(probe=lambda: sample)


def test_background_download_archive_draft_uses_no_desktop_tools(tmp_path):
    archive_dir = tmp_path / "downloads"
    archive_dir.mkdir()
    spec = draft_agent_workflow("download_archive", {
        "backend": "background",
        "roots": [str(tmp_path)],
        "directory": str(archive_dir),
        "files": [{"name": "report.txt", "url": "https://example.com/report.txt"}],
    })
    assert spec["options"]["backend"] == "background"
    assert spec["options"]["background_only"] is True
    assert not set(spec["allowed_tools"]) & FORBIDDEN_BACKGROUND_TOOLS
    assert spec["target"] == "local-files"


def test_background_batch_form_draft_compiles_csv_without_focus_window(tmp_path):
    csv_path = tmp_path / "rows.csv"
    csv_path.write_text("doc,state\n41,busy\n42,done\n", encoding="utf-8")
    spec = draft_agent_workflow("batch_form", {
        "backend": "background",
        "roots": [str(tmp_path)],
        "source": str(csv_path),
        "fields": [
            {"column": "doc", "field": "document_id", "type": "int"},
            {"column": "state", "field": "job_status", "transform": "strip"},
        ],
    })
    assert spec["allowed_tools"] == ["AC_fixture_set_state"]
    assert not set(spec["allowed_tools"]) & FORBIDDEN_BACKGROUND_TOOLS
    assert len(spec["actions"]) == 2
    assert spec["actions"][1]["arguments"] == {"document_id": 42, "job_status": "done"}
    assert {"kind": "semantic", "tool": "AC_fixture_set_state",
            "fields": {"document_id": 42, "job_status": "done"}} in spec["success_criteria"]


def test_background_transfer_draft_applies_transforms_without_focus_window():
    spec = draft_agent_workflow("transfer", {
        "backend": "background",
        "source_values": {"raw_id": " 99 ", "raw_state": "DONE"},
        "fields": [
            {"source": "raw_id", "destination": "document_id", "transform": "strip", "type": "int"},
            {"source": "raw_state", "destination": "job_status", "transform": "lower"},
        ],
    })
    assert spec["allowed_tools"] == ["AC_fixture_set_state"]
    assert spec["actions"][0]["arguments"] == {"document_id": 99, "job_status": "done"}
    assert not set(spec["allowed_tools"]) & FORBIDDEN_BACKGROUND_TOOLS


def test_background_workspace_draft_uses_services_and_refuses_window_positioning(tmp_path):
    doc = tmp_path / "notes.json"
    doc.write_text("{}", encoding="utf-8")
    spec = draft_agent_workflow("workspace", {
        "backend": "background",
        "roots": [str(tmp_path)],
        "documents": [str(doc)],
        "services": [{"action": "start", "expected_state": "running"}],
    })
    assert spec["allowed_tools"] == ["AC_service_start"]
    assert not set(spec["allowed_tools"]) & FORBIDDEN_BACKGROUND_TOOLS
    assert spec["options"]["approved_documents"] == [str(doc.resolve())]


@pytest.mark.parametrize("forbidden_key,forbidden_value", [
    ("apps", ["notepad"]),
    ("window_title", "Notepad"),
    ("windows", [{"window_title": "Notepad", "position": "left"}]),
    ("position", "left"),
    ("target", "local-desktop"),
])
def test_background_workflows_refuse_foreground_or_desktop_settings(forbidden_key, forbidden_value):
    with pytest.raises(AgentTaskError):
        draft_agent_workflow("workspace", {
            "backend": "background",
            forbidden_key: forbidden_value,
            "services": [{"action": "start"}],
        })


def test_m5_batch_form_and_transfer_end_to_end_without_desktop_interference(tmp_path):
    (tmp_path / "src.json").write_text(json.dumps({"_revision": 0, "code": "  abc  ", "status": "ready"}),
                                       encoding="utf-8")
    (tmp_path / "dst.json").write_text(json.dumps({"_revision": 0, "code": "", "status": "pending"}),
                                       encoding="utf-8")
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(BackgroundDocumentAdapter("src", tmp_path, "src.json"))
    session.register(BackgroundDocumentAdapter("dst", tmp_path, "dst.json"))

    batch_outcomes = run_background_batch_form(
        session, "dst",
        [{"code": "STEP1", "status": "busy"}, {"code": "STEP2", "status": "ready"}],
    )
    assert len(batch_outcomes) == 2 and all(item.verified for item in batch_outcomes)

    transfer_outcome = run_background_transfer(
        session, "src", "dst",
        (("code", "code", "strip"), ("status", "status", "upper")),
    )
    assert transfer_outcome.verified is True
    assert transfer_outcome.observation is not None
    assert dict(transfer_outcome.observation.fields) == {"code": "abc", "status": "READY"}
    assert transfer_outcome.noninterference.status == "undisturbed"
    assert verify_rooted_documents(tmp_path, ("src.json", "dst.json")) == ["src.json", "dst.json"]


def test_m5_fault_external_modification_after_observe_refuses_overwrite(tmp_path):
    doc_path = tmp_path / "shared.json"
    doc_path.write_text(json.dumps({"_revision": 0, "status": "ready"}), encoding="utf-8")
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(BackgroundDocumentAdapter("shared", tmp_path, "shared.json"))

    observed = session.observe(StateQuery("shared", ("status",)))
    # External writer mutates the document after our observe()
    doc_path.write_text(json.dumps({"_revision": 1, "status": "externally_changed"}), encoding="utf-8")

    receipt = session.perform(
        BackgroundCommand("shared", "op-1", "set_fields", {"fields": {"status": "done"}}),
        expected=observed.ref,
    )
    assert receipt.status == "refused" and receipt.result["code"] == "state_changed"
    assert json.loads(doc_path.read_text(encoding="utf-8"))["status"] == "externally_changed"


def test_m5_fault_cancel_during_commit_and_lost_reply_idempotent_recovery(tmp_path):
    doc_path = tmp_path / "recover.json"
    doc_path.write_text(json.dumps({"_revision": 0, "status": "ready"}), encoding="utf-8")
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(BackgroundDocumentAdapter("recover", tmp_path, "recover.json"))

    # 1. Cancel before commit
    observed = session.observe(StateQuery("recover", ("status",)))
    cmd = BackgroundCommand("recover", "op-recover-1", "set_fields", {"fields": {"status": "done"}})
    with pytest.raises(OperationCancelledError):
        session.perform(cmd, expected=observed.ref, checkpoint=lambda: (_ for _ in ()).throw(
            OperationCancelledError("cancelled")))
    assert json.loads(doc_path.read_text(encoding="utf-8"))["_revision"] == 0

    # 2. Commit succeeds, caller "loses" reply, retries same operation_id -> idempotent replay, single write
    first_receipt = session.perform(cmd, expected=observed.ref)
    retry_receipt = session.perform(cmd, expected=observed.ref)
    assert first_receipt.status == retry_receipt.status == "confirmed"
    assert first_receipt.revision == retry_receipt.revision == 1
    outcome = session.verify(retry_receipt, CompletionQuery("recover", {"status": "done"}, min_revision=1))
    assert outcome.verified is True


@pytest.mark.parametrize("ours, verified, reason", [((777,), False, "desktop_interference"), ((), True, "verified")])
def test_m5_only_a_disturbance_of_ours_fails_verification(tmp_path, monkeypatch, ours, verified, reason):
    monkeypatch.setattr(BackgroundDocumentAdapter, "owned_pids", lambda _self: ours)
    doc_path = tmp_path / "disturbed.json"
    doc_path.write_text(json.dumps({"_revision": 0, "status": "ready"}), encoding="utf-8")
    samples = iter([
        DesktopSample(10, 500, 100, 200, 1),  # observe before
        DesktopSample(10, 500, 100, 200, 1),  # observe after
        DesktopSample(10, 500, 100, 200, 1),  # perform before
        DesktopSample(10, 500, 100, 200, 1),  # perform after
        DesktopSample(10, 500, 100, 200, 1),  # verify observe before
        DesktopSample(99, 777, 100, 200, 2),  # verify observe after: another program came to the front
    ])
    session = BackgroundOperationSession(monitor=DesktopNoninterferenceMonitor(probe=lambda: next(samples)))
    session.register(BackgroundDocumentAdapter("disturbed", tmp_path, "disturbed.json"))

    obs = session.observe(StateQuery("disturbed", ("status",)))
    receipt = session.perform(
        BackgroundCommand("disturbed", "op-d", "set_fields", {"fields": {"status": "done"}}),
        expected=obs.ref,
    )
    outcome = session.verify(receipt, CompletionQuery("disturbed", {"status": "done"}, min_revision=1))
    assert (outcome.verified, outcome.reason) == (verified, reason)
