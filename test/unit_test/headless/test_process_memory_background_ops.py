"""Headless verification of background operations contract, document adapter, noninterference, and resource probe."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import threading

import pytest

from je_auto_control.utils.exception.control_signals import OperationCancelledError
from je_auto_control.utils.process_memory.background_ops import (
    BackgroundCommand, BackgroundDocumentAdapter, BackgroundOperationSession,
    CompletionQuery, DesktopNoninterferenceMonitor, DesktopSample,
    ObservationRef, StateQuery,
)
from je_auto_control.utils.process_memory.models import FailureReason, MemoryObservationError
from je_auto_control.utils.process_memory.resource_probe import ResourceSample, measure_resource_stability


def _undisturbed_monitor() -> DesktopNoninterferenceMonitor:
    sample = DesktopSample(foreground_hwnd=1001, foreground_pid=9000, cursor_x=400, cursor_y=300, last_input_tick=777)
    return DesktopNoninterferenceMonitor(probe=lambda: sample)


def _create_doc(tmp_path: Path, name: str = "record.json", data: dict | None = None) -> BackgroundDocumentAdapter:
    payload = {"_revision": 0, "status": "ready", "owner": "alice", "count": 1} if data is None else data
    (tmp_path / name).write_text(json.dumps(payload), encoding="utf-8")
    return BackgroundDocumentAdapter("doc-1", tmp_path, name, allowed_fields=("status", "owner", "count"))


def test_document_adapter_observe_perform_and_independent_verify(tmp_path):
    adapter = _create_doc(tmp_path)
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(adapter)

    initial = session.observe(StateQuery("doc-1", ("status", "count")))
    assert initial.ref.revision == 0
    assert dict(initial.fields) == {"status": "ready", "count": 1}
    assert initial.noninterference.status == "undisturbed"

    cmd = BackgroundCommand("doc-1", "op-1", "set_fields", {"fields": {"status": "done", "count": 2}})
    receipt = session.perform(cmd, expected=initial.ref)
    assert receipt.status == "confirmed" and receipt.revision == 1
    assert receipt.noninterference.status == "undisturbed"

    outcome = session.verify(receipt, CompletionQuery("doc-1", {"status": "done", "count": 2}, min_revision=1))
    assert outcome.verified is True and outcome.reason == "verified"
    assert outcome.observation is not None and outcome.observation.ref.revision == 1
    assert json.loads((tmp_path / "record.json").read_text(encoding="utf-8"))["_revision"] == 1


def test_document_adapter_idempotency_conflict_and_stale_revision(tmp_path):
    adapter = _create_doc(tmp_path)
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(adapter)

    initial = session.observe(StateQuery("doc-1", ("status",)))
    cmd = BackgroundCommand("doc-1", "op-same", "set_fields", {"fields": {"status": "busy"}})
    first = session.perform(cmd, expected=initial.ref)
    replay = session.perform(cmd, expected=initial.ref)
    assert first.status == replay.status == "confirmed"
    assert first.revision == replay.revision == 1

    conflicting = BackgroundCommand("doc-1", "op-same", "set_fields", {"fields": {"status": "done"}})
    conflict_receipt = session.perform(conflicting, expected=initial.ref)
    assert conflict_receipt.status == "refused" and conflict_receipt.result["code"] == "operation_conflict"

    stale = BackgroundCommand("doc-1", "op-stale", "set_fields", {"fields": {"status": "done"}})
    stale_receipt = session.perform(stale, expected=initial.ref)
    assert stale_receipt.status == "refused" and stale_receipt.result["code"] == "state_changed"


def test_document_adapter_export_and_root_containment(tmp_path):
    adapter = _create_doc(tmp_path)
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(adapter)

    obs = session.observe(StateQuery("doc-1", ("status",)))
    export_cmd = BackgroundCommand("doc-1", "op-exp-1", "export_document", {"destination": "exports/out.json"})
    receipt = session.perform(export_cmd, expected=obs.ref)
    assert receipt.status == "confirmed"
    exported = json.loads((tmp_path / "exports" / "out.json").read_text(encoding="utf-8"))
    assert exported == {"status": "ready", "owner": "alice", "count": 1}

    duplicate = BackgroundCommand("doc-1", "op-exp-2", "export_document", {"destination": "exports/out.json"})
    refused = session.perform(duplicate, expected=obs.ref)
    assert refused.status == "refused" and refused.result["code"] == "destination_exists"

    escape = BackgroundCommand("doc-1", "op-exp-3", "export_document", {"destination": "../outside.json"})
    with pytest.raises(MemoryObservationError) as caught:
        session.perform(escape, expected=obs.ref)
    assert caught.value.reason is FailureReason.ACCESS_DENIED


def test_document_adapter_refuses_desktop_actions_and_ledger_overflow(tmp_path):
    adapter = BackgroundDocumentAdapter("doc-small", tmp_path, "record.json", max_operations=1)
    (tmp_path / "record.json").write_text(json.dumps({"_revision": 0, "status": "ready"}), encoding="utf-8")
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(adapter)
    obs = session.observe(StateQuery("doc-small", ("status",)))

    for forbidden in ("click", "focus", "type_text"):
        with pytest.raises(MemoryObservationError) as caught:
            session.perform(BackgroundCommand("doc-small", "op-bad", forbidden, {}), expected=obs.ref)
        assert caught.value.reason is FailureReason.UNSUPPORTED

    ok = session.perform(BackgroundCommand("doc-small", "op-1", "set_fields", {"fields": {"status": "done"}}),
                         expected=obs.ref)
    assert ok.status == "confirmed"
    obs2 = session.observe(StateQuery("doc-small", ("status",)))
    full = session.perform(BackgroundCommand("doc-small", "op-2", "set_fields", {"fields": {"status": "ready"}}),
                           expected=obs2.ref)
    assert full.status == "refused" and full.result["code"] == "operation_limit"


def test_read_only_adapter_refuses_mutation_without_fallback():
    class ReadOnlyAdapter:
        target_id = "uia-ro"
        supports_mutation = False
        sources = ("uia_readonly",)

        def owned_pids(self) -> tuple[int, ...]:
            return (1234,)

        def observe(self, query, *, checkpoint):
            checkpoint()
            return 3, "digest-ro", {name: "ok" for name in query.fields}

        def perform(self, command, expected, *, checkpoint):
            raise AssertionError("read-only adapter must never be asked to mutate")

    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(ReadOnlyAdapter())
    obs = session.observe(StateQuery("uia-ro", ("label",)))
    assert dict(obs.fields) == {"label": "ok"}
    with pytest.raises(MemoryObservationError) as caught:
        session.perform(BackgroundCommand("uia-ro", "op-1", "set_fields", {"fields": {"label": "x"}}),
                        expected=obs.ref)
    assert caught.value.reason is FailureReason.UNSUPPORTED


@pytest.mark.parametrize("after_sample,owned_pids,expected_detail", [
    (DesktopSample(2002, 9000, 400, 300, 777), (), "foreground_changed"),
    (DesktopSample(1001, 9000, 401, 300, 777), (), "cursor_moved"),
    (DesktopSample(1001, 9000, 400, 300, 778), (), "input_tick_advanced"),
    (DesktopSample(2002, 9001, 900, 10, 999), (5555,), "foreground_changed"),
])
def test_what_the_user_does_meanwhile_is_theirs(after_sample, owned_pids, expected_detail):
    before = DesktopSample(1001, 9000, 400, 300, 777)
    monitor = DesktopNoninterferenceMonitor(probe=lambda: before)
    evidence = monitor.evaluate(before, after_sample, owned_pids=owned_pids)
    assert evidence.status == "user_active" and evidence.detail == expected_detail
    assert evidence.disturbed is False


def test_a_program_of_ours_in_front_or_real_input_sent_is_a_disturbance():
    before = DesktopSample(1001, 9000, 400, 300, 777)
    monitor = DesktopNoninterferenceMonitor(probe=lambda: before)
    stolen = monitor.evaluate(before, DesktopSample(1001, 5555, 400, 300, 777), owned_pids=(5555,))
    assert (stolen.status, stolen.detail, stolen.disturbed) == ("disturbed", "owned_process_in_foreground", True)
    sent = monitor.evaluate(before, before, sent_input=True)
    assert (sent.status, sent.detail, sent.disturbed) == ("disturbed", "real_input_sent", True)


def test_a_watch_asks_about_programs_started_while_it_runs():
    ours, seen = DesktopSample(7, 5555, 400, 300, 777), threading.Event()
    samples = iter([DesktopSample(1001, 9000, 400, 300, 777), ours])

    def probe():
        reading = next(samples, None)
        if reading is None:
            seen.set()
        return reading or DesktopSample(1001, 9000, 400, 300, 777)

    with DesktopNoninterferenceMonitor(probe=probe).watch(interval_s=0.001, owns=lambda pid: pid == 5555) as watch:
        assert seen.wait(10)
    assert watch.evidence.status == "disturbed"


def test_a_disturbance_while_the_command_ran_fails_the_check_after_it(tmp_path):
    (tmp_path / "doc.json").write_text(json.dumps({"_revision": 0, "status": "ready"}), encoding="utf-8")
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(BackgroundDocumentAdapter("doc", tmp_path, "doc.json"))
    observed = session.observe(StateQuery("doc", ("status",)))
    receipt = session.perform(BackgroundCommand("doc", "op", "set_fields", {"fields": {"status": "done"}}),
                              expected=observed.ref)
    stolen = replace(receipt, noninterference=replace(receipt.noninterference, status="disturbed"))
    assert session.verify(receipt, CompletionQuery("doc", {"status": "done"})).reason == "verified"
    assert session.verify(stolen, CompletionQuery("doc", {"status": "done"})).reason == "desktop_interference"


def test_disabled_monitor_reports_honest_not_verified():
    monitor = DesktopNoninterferenceMonitor(enabled=False)
    assert monitor.sample() is None
    evidence = monitor.evaluate(None, None)
    assert evidence.status == "not_verified"


def test_cancellation_propagates_cleanly_through_session(tmp_path):
    adapter = _create_doc(tmp_path)
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(adapter)

    def cancelled():
        raise OperationCancelledError("user stopped task")

    with pytest.raises(OperationCancelledError):
        session.observe(StateQuery("doc-1", ("status",)), checkpoint=cancelled)


def test_resource_stability_passes_when_bounded_and_fails_on_handle_or_memory_leak():
    stable = measure_resource_stability(
        5, lambda _: None, warmup=1, max_handle_growth=4, max_working_set_growth=1024,
        probe=lambda: ResourceSample(100, 10_000),
    )
    assert stable.passed is True and stable.reason == "within_bounds"

    counts = iter([100, 102, 106, 112])
    leaking_handles = measure_resource_stability(
        3, lambda _: None, warmup=0, max_handle_growth=5, max_working_set_growth=1024,
        probe=lambda: ResourceSample(next(counts), 10_000),
    )
    assert leaking_handles.passed is False and leaking_handles.reason == "handle_growth_exceeded"
    assert leaking_handles.max_handle_delta == 12

    mems = iter([10_000, 12_000, 20_000])
    leaking_memory = measure_resource_stability(
        2, lambda _: None, warmup=0, max_handle_growth=5, max_working_set_growth=4096,
        probe=lambda: ResourceSample(100, next(mems)),
    )
    assert leaking_memory.passed is False and leaking_memory.reason == "working_set_growth_exceeded"


def test_verify_detects_target_mismatch_and_refused_receipt(tmp_path):
    adapter = _create_doc(tmp_path)
    session = BackgroundOperationSession(monitor=_undisturbed_monitor())
    session.register(adapter)
    ref = ObservationRef("obs-bad", "doc-1", 99, adapter.identity_digest)
    refused = session.perform(BackgroundCommand("doc-1", "op-x", "set_fields", {"fields": {"status": "done"}}),
                              expected=ref)
    outcome = session.verify(refused, CompletionQuery("doc-1", {"status": "done"}))
    assert outcome.verified is False and outcome.reason == "receipt_refused"
