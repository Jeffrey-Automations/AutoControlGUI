"""Typed background-only observe/act/verify contract, noninterference monitor, and document adapter."""
from __future__ import annotations

import ctypes
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from types import MappingProxyType
from typing import Any, Callable, Mapping, Protocol

from .models import FailureReason, MemoryObservationError

_MAX_DOC_BYTES = 1 << 20
_MAX_LEDGER_ENTRIES = 256
_MAX_FIELD_COUNT = 128
_SCALAR_TYPES = (str, int, float, bool, type(None))


def _freeze_mapping(values: Mapping[str, Any]) -> Mapping[str, Any]:
    return MappingProxyType(dict(values))


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _valid_identifier(value: str) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 128 or not value.isascii():
        return False
    return all(ch.isalnum() or ch in "_.:-" for ch in value)


@dataclass(frozen=True)
class DesktopSample:
    """Single read-only desktop witness reading; never activates windows or injects input."""

    foreground_hwnd: int
    foreground_pid: int
    cursor_x: int
    cursor_y: int
    last_input_tick: int


@dataclass(frozen=True)
class NoninterferenceEvidence:
    """Outcome of checking that background work did not disturb the active desktop."""

    status: str
    foreground_unchanged: bool | None = None
    cursor_unchanged: bool | None = None
    input_idle_unchanged: bool | None = None
    owned_foreground_stolen: bool | None = None
    samples: int = 0
    detail: str = ""


@dataclass(frozen=True)
class StateQuery:
    """Bounded read-only state request for a registered background target."""

    target_id: str
    fields: tuple[str, ...]
    expected_kind: str = ""

    def __post_init__(self) -> None:
        if not _valid_identifier(self.target_id):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        if (not isinstance(self.fields, tuple) or not 1 <= len(self.fields) <= _MAX_FIELD_COUNT
                or len(set(self.fields)) != len(self.fields)
                or not all(_valid_identifier(name) for name in self.fields)):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)


@dataclass(frozen=True)
class BackgroundCommand:
    """Idempotent, schema-checked background mutation command."""

    target_id: str
    operation_id: str
    action: str
    arguments: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (not _valid_identifier(self.target_id)
                or not _valid_identifier(self.operation_id)
                or not _valid_identifier(self.action)
                or not isinstance(self.arguments, Mapping)):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        object.__setattr__(self, "arguments", _freeze_mapping(self.arguments))


@dataclass(frozen=True)
class CompletionQuery:
    """Independent post-action verification criteria."""

    target_id: str
    expected_fields: Mapping[str, Any]
    min_revision: int | None = None

    def __post_init__(self) -> None:
        if (not _valid_identifier(self.target_id)
                or not isinstance(self.expected_fields, Mapping)
                or not 1 <= len(self.expected_fields) <= _MAX_FIELD_COUNT
                or not all(_valid_identifier(key) for key in self.expected_fields)):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        if self.min_revision is not None and (
                type(self.min_revision) is not int or self.min_revision < 0):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        object.__setattr__(self, "expected_fields", _freeze_mapping(self.expected_fields))


@dataclass(frozen=True)
class ObservationRef:
    """Grounded observation token tying a command to a verified target revision."""

    observation_id: str
    target_id: str
    revision: int
    identity_digest: str


@dataclass(frozen=True)
class BackgroundObservation:
    """Structured state read from a background target with noninterference evidence."""

    ref: ObservationRef
    fields: Mapping[str, Any]
    sources: tuple[str, ...]
    noninterference: NoninterferenceEvidence


@dataclass(frozen=True)
class BackgroundReceipt:
    """Command outcome returned by a background adapter without trusting it as proof."""

    operation_id: str
    target_id: str
    status: str
    revision: int | None
    result: Mapping[str, Any]
    noninterference: NoninterferenceEvidence


@dataclass(frozen=True)
class VerificationOutcome:
    """Independent readback result after a background command."""

    verified: bool
    observation: BackgroundObservation | None
    reason: str
    noninterference: NoninterferenceEvidence


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("dwTime", ctypes.c_uint32)]


def native_desktop_sample() -> DesktopSample:
    """Read foreground HWND/PID, cursor position, and last-input tick without disturbing desktop."""
    if sys.platform != "win32":
        raise MemoryObservationError(FailureReason.UNSUPPORTED)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    user32.GetWindowThreadProcessId.restype = ctypes.c_uint32
    user32.GetCursorPos.argtypes = [ctypes.POINTER(_Point)]
    user32.GetCursorPos.restype = ctypes.c_int
    user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LastInputInfo)]
    user32.GetLastInputInfo.restype = ctypes.c_int

    hwnd = int(user32.GetForegroundWindow() or 0)
    pid = ctypes.c_uint32(0)
    if hwnd:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    point = _Point()
    cursor_ok = bool(user32.GetCursorPos(ctypes.byref(point)))
    last_input = _LastInputInfo(cbSize=ctypes.sizeof(_LastInputInfo))
    input_ok = bool(user32.GetLastInputInfo(ctypes.byref(last_input)))
    if not cursor_ok or not input_ok:
        raise MemoryObservationError(FailureReason.UNREADABLE_REGION)
    return DesktopSample(hwnd, int(pid.value), int(point.x), int(point.y), int(last_input.dwTime))


class DesktopNoninterferenceMonitor:
    """Compare read-only desktop state before and after background work."""

    def __init__(self, *, probe: Callable[[], DesktopSample] | None = None,
                 enabled: bool = True) -> None:
        self._probe = probe
        self._enabled = enabled

    def sample(self) -> DesktopSample | None:
        """Capture one desktop sample, or None when unavailable/disabled."""
        if not self._enabled:
            return None
        if self._probe is not None:
            return self._probe()
        if sys.platform != "win32":
            return None
        return native_desktop_sample()

    def evaluate(self, before: DesktopSample | None, after: DesktopSample | None,
                 *, owned_pids: tuple[int, ...] = ()) -> NoninterferenceEvidence:
        """Evaluate whether foreground, cursor, and input tick stayed undisturbed."""
        if before is None or after is None:
            return NoninterferenceEvidence(status="not_verified", samples=0, detail="monitor_unavailable")
        return self.evaluate_series((before, after), owned_pids=owned_pids)

    def evaluate_series(self, samples: tuple[DesktopSample, ...] | list[DesktopSample],
                        *, owned_pids: tuple[int, ...] = ()) -> NoninterferenceEvidence:
        """Evaluate every intermediate sample so transient mid-operation interference is caught."""
        if len(samples) < 2:
            return NoninterferenceEvidence(status="not_verified", samples=len(samples),
                                           detail="monitor_unavailable")
        stolen = _any_owned_foreground(samples, owned_pids)
        foreground_same, cursor_same, input_same = _series_unchanged(samples)
        detail = _noninterference_detail(stolen, foreground_same, cursor_same, input_same)
        return NoninterferenceEvidence(
            status="passed" if detail == "undisturbed" else "failed",
            foreground_unchanged=foreground_same,
            cursor_unchanged=cursor_same,
            input_idle_unchanged=input_same,
            owned_foreground_stolen=stolen,
            samples=len(samples),
            detail=detail,
        )

    def watch(self, *, interval_s: float = 0.005,
              owned_pids: tuple[int, ...] = ()) -> ContinuousNoninterferenceWatcher:
        """Return a context manager that polls continuously during an operation."""
        return ContinuousNoninterferenceWatcher(self, interval_s=interval_s, owned_pids=owned_pids)


def _any_owned_foreground(samples: tuple[DesktopSample, ...] | list[DesktopSample],
                          owned_pids: tuple[int, ...]) -> bool:
    owned_set = {pid for pid in owned_pids if isinstance(pid, int) and pid > 0}
    return any(item.foreground_pid in owned_set for item in samples)


def _series_unchanged(samples: tuple[DesktopSample, ...] | list[DesktopSample]) -> tuple[bool, bool, bool]:
    base = samples[0]
    rest = samples[1:]
    fg_same = all((s.foreground_hwnd, s.foreground_pid) == (base.foreground_hwnd, base.foreground_pid) for s in rest)
    cur_same = all((s.cursor_x, s.cursor_y) == (base.cursor_x, base.cursor_y) for s in rest)
    inp_same = all(s.last_input_tick == base.last_input_tick for s in rest)
    return fg_same, cur_same, inp_same


class ContinuousNoninterferenceWatcher:
    """Continuously sample desktop state in a daemon thread to catch transient disturbances."""

    def __init__(self, monitor: DesktopNoninterferenceMonitor, *,
                 interval_s: float = 0.005, owned_pids: tuple[int, ...] = ()) -> None:
        self._monitor = monitor
        self._interval = max(0.001, min(float(interval_s), 1.0))
        self._owned_pids = owned_pids
        self._samples: list[DesktopSample] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.evidence: NoninterferenceEvidence = NoninterferenceEvidence(status="not_verified")

    def _record(self) -> None:
        reading = self._monitor.sample()
        if reading is not None:
            with self._lock:
                self._samples.append(reading)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self._record()

    def __enter__(self) -> ContinuousNoninterferenceWatcher:
        self._record()
        self._thread = threading.Thread(target=self._run, daemon=True, name="AutoControlNoninterference")
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._record()
        with self._lock:
            captured = tuple(self._samples)
        self.evidence = self._monitor.evaluate_series(captured, owned_pids=self._owned_pids)


def _noninterference_detail(stolen: bool, foreground_same: bool,
                            cursor_same: bool, input_same: bool) -> str:
    if stolen:
        return "owned_process_in_foreground"
    if not foreground_same:
        return "foreground_changed"
    if not cursor_same:
        return "cursor_moved"
    if not input_same:
        return "input_tick_advanced"
    return "undisturbed"


class BackgroundTargetAdapter(Protocol):
    """Uniform contract for background-only adapters."""

    target_id: str
    supports_mutation: bool
    sources: tuple[str, ...]

    def owned_pids(self) -> tuple[int, ...]: ...

    def observe(self, query: StateQuery, *,
                checkpoint: Callable[[], None]) -> tuple[int, str, dict[str, Any]]: ...

    def perform(self, command: BackgroundCommand, expected: ObservationRef, *,
                checkpoint: Callable[[], None]) -> tuple[str, int | None, dict[str, Any]]: ...


def _ensure_contained(root: Path, candidate: Path) -> Path:
    resolved_root = root.resolve(strict=True)
    if candidate.is_symlink():
        raise MemoryObservationError(FailureReason.ACCESS_DENIED)
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(resolved_root)
    except ValueError:
        raise MemoryObservationError(FailureReason.ACCESS_DENIED) from None
    return resolved


def _read_bounded_json(path: Path, max_bytes: int) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        raise MemoryObservationError(FailureReason.UNREADABLE_REGION)
    with path.open("rb") as stream:
        raw = stream.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise MemoryObservationError(FailureReason.BUDGET_EXCEEDED)
    try:
        loaded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise MemoryObservationError(FailureReason.DECODE_FAILED) from None
    if not isinstance(loaded, dict):
        raise MemoryObservationError(FailureReason.DECODE_FAILED)
    return loaded


def _atomic_write_json(path: Path, payload: Mapping[str, Any], max_bytes: int) -> None:
    encoded = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")
    if len(encoded) > max_bytes:
        raise MemoryObservationError(FailureReason.BUDGET_EXCEEDED)
    fd, tmp_name = tempfile.mkstemp(prefix=".bgdoc-", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _validate_document_fields(fields: object, allowed: frozenset[str] | None) -> dict[str, Any]:
    if not isinstance(fields, Mapping) or not 1 <= len(fields) <= _MAX_FIELD_COUNT:
        raise MemoryObservationError(FailureReason.UNSUPPORTED)
    validated: dict[str, Any] = {}
    for key, value in fields.items():
        if not _valid_identifier(key) or key.startswith("_"):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        if allowed is not None and key not in allowed:
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        if not isinstance(value, _SCALAR_TYPES):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        validated[key] = value
    return validated


@dataclass(frozen=True)
class _LedgerEntry:
    fingerprint: str
    status: str
    revision: int | None
    result: Mapping[str, Any]


class BackgroundDocumentAdapter:
    """Rooted structured JSON document adapter with CAS revisions and zero desktop input."""

    supports_mutation = True
    sources = ("document_file",)

    def __init__(self, target_id: str, root: Path, relative_path: str, *,
                 allowed_fields: tuple[str, ...] | None = None,
                 max_bytes: int = _MAX_DOC_BYTES,
                 max_operations: int = _MAX_LEDGER_ENTRIES) -> None:
        if not _valid_identifier(target_id):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        self.target_id = target_id
        self._root = Path(root).resolve(strict=True)
        self._path = _ensure_contained(self._root, self._root / relative_path)
        self._allowed = None if allowed_fields is None else frozenset(allowed_fields)
        self._max_bytes = max_bytes
        self._max_operations = max_operations
        rel = self._path.relative_to(self._root).as_posix()
        self._identity_digest = hashlib.sha256(f"bgdoc:{target_id}:{rel}".encode("utf-8")).hexdigest()
        self._ledger: dict[str, _LedgerEntry] = {}
        self._lock = threading.RLock()

    @property
    def identity_digest(self) -> str:
        """Stable digest identifying the rooted document target."""
        return self._identity_digest

    def owned_pids(self) -> tuple[int, ...]:
        """Document adapter spawns no GUI windows or child processes."""
        return ()

    def _load(self) -> tuple[int, dict[str, Any]]:
        data = _read_bounded_json(self._path, self._max_bytes)
        revision = data.get("_revision", 0)
        if type(revision) is not int or revision < 0:
            raise MemoryObservationError(FailureReason.DECODE_FAILED)
        return revision, data

    def observe(self, query: StateQuery, *,
                checkpoint: Callable[[], None]) -> tuple[int, str, dict[str, Any]]:
        """Read requested fields directly from disk without caching."""
        checkpoint()
        with self._lock:
            revision, data = self._load()
            result: dict[str, Any] = {}
            for name in query.fields:
                if name.startswith("_") or (self._allowed is not None and name not in self._allowed):
                    raise MemoryObservationError(FailureReason.UNSUPPORTED)
                if name not in data:
                    raise MemoryObservationError(FailureReason.DECODE_FAILED)
                value = data[name]
                if not isinstance(value, _SCALAR_TYPES):
                    raise MemoryObservationError(FailureReason.DECODE_FAILED)
                result[name] = value
            return revision, self._identity_digest, result

    def perform(self, command: BackgroundCommand, expected: ObservationRef, *,
                checkpoint: Callable[[], None]) -> tuple[str, int | None, dict[str, Any]]:
        """Execute one grounded, idempotent document command without touching the desktop."""
        checkpoint()
        if command.action not in ("set_fields", "export_document"):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        with self._lock:
            if expected.target_id != self.target_id or expected.identity_digest != self._identity_digest:
                return "refused", None, {"code": "target_changed"}
            fingerprint = _canonical_json({
                "action": command.action,
                "arguments": dict(command.arguments),
                "expected_revision": expected.revision,
            })
            existing = self._ledger.get(command.operation_id)
            if existing is not None:
                if existing.fingerprint == fingerprint:
                    return existing.status, existing.revision, dict(existing.result)
                return "refused", None, {"code": "operation_conflict"}
            if len(self._ledger) >= self._max_operations:
                return "refused", None, {"code": "operation_limit"}
            if command.action == "set_fields":
                outcome = self._apply_set_fields(command, expected, checkpoint)
            else:
                outcome = self._apply_export(command, expected, checkpoint)
            self._ledger[command.operation_id] = _LedgerEntry(
                fingerprint, outcome[0], outcome[1], _freeze_mapping(outcome[2]))
            return outcome

    def _apply_set_fields(self, command: BackgroundCommand, expected: ObservationRef,
                          checkpoint: Callable[[], None]) -> tuple[str, int | None, dict[str, Any]]:
        raw_fields = command.arguments.get("fields")
        updates = _validate_document_fields(raw_fields, self._allowed)
        current_revision, data = self._load()
        if current_revision != expected.revision:
            return "refused", current_revision, {"code": "state_changed"}
        checkpoint()
        updated = dict(data)
        updated.update(updates)
        next_revision = current_revision + 1
        updated["_revision"] = next_revision
        _atomic_write_json(self._path, updated, self._max_bytes)
        return "confirmed", next_revision, {
            "comparison": "atomic", "fields": updates, "revision": next_revision,
        }

    def _apply_export(self, command: BackgroundCommand, expected: ObservationRef,
                      checkpoint: Callable[[], None]) -> tuple[str, int | None, dict[str, Any]]:
        destination = command.arguments.get("destination")
        allow_overwrite = bool(command.arguments.get("allow_overwrite", False))
        if not isinstance(destination, str) or not destination or "\\" in destination:
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        target_path = _ensure_contained(self._root, self._root / destination)
        if target_path == self._path:
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        current_revision, data = self._load()
        if current_revision != expected.revision:
            return "refused", current_revision, {"code": "state_changed"}
        if target_path.exists() and not allow_overwrite:
            return "refused", current_revision, {"code": "destination_exists"}
        checkpoint()
        target_path.parent.mkdir(parents=True, exist_ok=True)
        exported = {key: value for key, value in data.items() if not key.startswith("_")}
        _atomic_write_json(target_path, exported, self._max_bytes)
        return "confirmed", current_revision, {
            "exported": target_path.relative_to(self._root).as_posix(),
            "field_count": len(exported),
            "revision": current_revision,
        }


class BackgroundOperationSession:
    """Coordinate observe -> perform -> independent verify with noninterference evidence."""

    def __init__(self, *, monitor: DesktopNoninterferenceMonitor | None = None) -> None:
        self._adapters: dict[str, BackgroundTargetAdapter] = {}
        self._monitor = DesktopNoninterferenceMonitor() if monitor is None else monitor

    def register(self, adapter: BackgroundTargetAdapter) -> None:
        """Register one reviewed background adapter under its unique target_id."""
        if not _valid_identifier(adapter.target_id):
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        self._adapters[adapter.target_id] = adapter

    def _adapter(self, target_id: str) -> BackgroundTargetAdapter:
        adapter = self._adapters.get(target_id)
        if adapter is None:
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        return adapter

    def observe(self, query: StateQuery, *,
                checkpoint: Callable[[], None] = lambda: None) -> BackgroundObservation:
        """Read grounded state from a registered background target."""
        adapter = self._adapter(query.target_id)
        before = self._monitor.sample()
        revision, identity_digest, fields = adapter.observe(query, checkpoint=checkpoint)
        after = self._monitor.sample()
        evidence = self._monitor.evaluate(before, after, owned_pids=adapter.owned_pids())
        ref = ObservationRef(f"obs_{secrets.token_hex(8)}", query.target_id, revision, identity_digest)
        return BackgroundObservation(ref, _freeze_mapping(fields), adapter.sources, evidence)

    def perform(self, command: BackgroundCommand, *, expected: ObservationRef,
                checkpoint: Callable[[], None] = lambda: None) -> BackgroundReceipt:
        """Execute a grounded background command; refuses read-only targets without fallback."""
        adapter = self._adapter(command.target_id)
        if not adapter.supports_mutation:
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        before = self._monitor.sample()
        status, revision, result = adapter.perform(command, expected, checkpoint=checkpoint)
        after = self._monitor.sample()
        evidence = self._monitor.evaluate(before, after, owned_pids=adapter.owned_pids())
        return BackgroundReceipt(command.operation_id, command.target_id, status, revision,
                                 _freeze_mapping(result), evidence)

    def verify(self, receipt: BackgroundReceipt, query: CompletionQuery, *,
               checkpoint: Callable[[], None] = lambda: None) -> VerificationOutcome:
        """Verify completion by reading state independently from the adapter."""
        if receipt.target_id != query.target_id:
            raise MemoryObservationError(FailureReason.UNSUPPORTED)
        if receipt.status != "confirmed":
            return VerificationOutcome(False, None, f"receipt_{receipt.status}", receipt.noninterference)
        observation = self.observe(StateQuery(query.target_id, tuple(query.expected_fields)),
                                   checkpoint=checkpoint)
        reason = _verification_reason(receipt, query, observation)
        return VerificationOutcome(reason == "verified", observation, reason, observation.noninterference)


def _verification_reason(receipt: BackgroundReceipt, query: CompletionQuery,
                         observation: BackgroundObservation) -> str:
    if query.min_revision is not None and observation.ref.revision < query.min_revision:
        return "revision_below_expected"
    if receipt.revision is not None and observation.ref.revision < receipt.revision:
        return "readback_behind_receipt"
    if any(observation.fields.get(k) != v for k, v in query.expected_fields.items()):
        return "field_mismatch"
    if observation.noninterference.status == "failed":
        return "desktop_interference"
    return "verified"
