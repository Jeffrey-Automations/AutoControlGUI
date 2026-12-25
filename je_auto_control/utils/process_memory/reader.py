"""Adapter-owned semantic observations with bounded reads and retained cleanup ownership."""
from __future__ import annotations

from dataclasses import dataclass
import functools
import threading
import time
from typing import Callable, Mapping, NoReturn, TypeVar
from uuid import uuid4

from je_auto_control.utils.exception.cancellation import cancellation_checkpoint
from je_auto_control.utils.exception.control_signals import raise_if_run_interrupted
from je_auto_control.utils.executor.run_control import ExecutionStopped
from je_auto_control.utils.process_memory.models import (
    FailureReason, MemoryObservationError, MemoryRegion, ModuleSpan, Observation, ObservationFailure,
    ObservationResult, ProcessHandle, ProcessIdentity, ProcessProvider, ReadPlan, ReviewedProbe, Scalar,
    _identifier,
)

_T = TypeVar("_T")


class _ObservationFailed(MemoryObservationError):
    """Only reader-owned failures are converted to results; authority callbacks are not."""


def _preserve_interruption(error: BaseException) -> None:
    if isinstance(error, ExecutionStopped):
        raise error
    raise_if_run_interrupted(error)


def _provider_call(call: Callable[[], _T]) -> _T:
    try:
        return call()
    except Exception as error:  # reason: sanitize provider detail, preserving interruption signals
        _preserve_interruption(error)
        reason = FailureReason.TARGET_CHANGED
        if isinstance(error, PermissionError):
            reason = FailureReason.ACCESS_DENIED
        elif isinstance(error, MemoryObservationError) and isinstance(error.reason, FailureReason):
            reason = error.reason
        raise _ObservationFailed(reason) from None


def _fail(reason: FailureReason) -> NoReturn:
    raise _ObservationFailed(reason)


def _range(address: int, size: int, bits: int) -> None:
    if (type(address) is not int or type(size) is not int or address < 0 or size <= 0
            or address >= 1 << bits or size > (1 << bits) - address):
        _fail(FailureReason.UNREADABLE_REGION)


def _region_metadata(value: MemoryRegion, bits: int) -> None:
    _range(value.base, value.size, bits)
    if (any(type(flag) is not bool for flag in (value.committed, value.readable, value.guard))
            or type(value.allocation) is not int or not 0 <= value.allocation < 1 << bits
            or type(value.protection) is not int or not 0 <= value.protection < 1 << 32):
        _fail(FailureReason.UNREADABLE_REGION)


def _allows_fields(selected: tuple[str, ...], allowed: tuple[str, ...]) -> bool:
    return bool(selected) and len(set(selected)) == len(selected) and set(selected) <= set(allowed)


def _reviewed_for(expected: ProcessIdentity, probe: ReviewedProbe) -> bool:
    return (expected.executable == probe.executable and expected.version in probe.versions
            and expected.architecture in probe.architectures)


@dataclass
class _Operation:
    expected: ProcessIdentity
    probe: ReviewedProbe
    checkpoint: Callable[[], None]
    clock: Callable[[], float]
    deadline: float
    poll: Callable[[], None]
    bytes_read: int = 0
    regions_read: int = 0

    def check(self) -> None:
        """Between metadata queries: the caller's poll, which may be lighter than its checkpoint."""
        self.poll()
        self._expire()

    def authorize(self) -> None:
        """The caller's full checkpoint: before the target's memory is read and before bytes are used."""
        self.checkpoint()
        self._expire()

    def _expire(self) -> None:
        if self.clock() >= self.deadline:
            _fail(FailureReason.DEADLINE_EXCEEDED)

    def identity(self, handle: ProcessHandle) -> None:
        self.check()
        if _provider_call(handle.identity) != self.expected:
            _fail(FailureReason.TARGET_CHANGED)
        self.check()

    def region(self, handle: ProcessHandle, address: int) -> MemoryRegion:
        self.check()
        value = _provider_call(lambda: handle.query_region(address))
        self.check()
        if not isinstance(value, MemoryRegion):
            _fail(FailureReason.UNREADABLE_REGION)
        _region_metadata(value, self.expected.pointer_bits)
        if (not value.base <= address < value.base + value.size or not value.committed
                or not value.readable or value.guard):
            _fail(FailureReason.UNREADABLE_REGION)
        return value

    def read(self, handle: ProcessHandle, address: int, size: int) -> bytes:
        _range(address, size, self.expected.pointer_bits)
        if size > self.probe.max_bytes - self.bytes_read:
            _fail(FailureReason.BUDGET_EXCEEDED)
        collected = bytearray()
        while len(collected) < size:
            self.identity(handle)
            if self.regions_read >= self.probe.max_regions:
                _fail(FailureReason.BUDGET_EXCEEDED)
            current = address + len(collected)
            region = self.region(handle, current)
            count = min(size - len(collected), region.base + region.size - current)
            self.bytes_read += count
            self.regions_read += 1
            self.authorize()
            chunk = _provider_call(functools.partial(handle.read, current, count))
            self.check()
            if type(chunk) is not bytes or len(chunk) != count:
                _fail(FailureReason.PARTIAL_READ)
            if self.region(handle, current) != region:
                _fail(FailureReason.TARGET_CHANGED)
            self.identity(handle)
            collected.extend(chunk)
        return bytes(collected)


    def module(self, handle: ProcessHandle) -> ModuleSpan:
        """The main image, bound to the mapping it claims: its base must start an allocation."""
        self.identity(handle)
        value = _provider_call(handle.main_module)
        self.check()
        if not isinstance(value, ModuleSpan):
            _fail(FailureReason.UNREADABLE_REGION)
        _range(value.base, value.size, self.expected.pointer_bits)
        if self.region(handle, value.base).allocation != value.base:
            _fail(FailureReason.TARGET_CHANGED)
        self.identity(handle)
        return value


class _ResolverView:
    """Budgeted reads and the measured main module for one ``resolve`` call, then nothing.

    A failure raised by the reader's own checks (budget, deadline, changed
    target, the live checkpoint) is kept, so a resolver that catches it cannot
    turn it into a plan: the reader raises it again once ``resolve`` returns.
    """

    def __init__(self, operation: _Operation, handle: ProcessHandle) -> None:
        self._operation, self._handle = operation, handle
        self.failure: BaseException | None = None
        self.live = True

    def _call(self, call: Callable[[], _T]) -> _T:
        if not self.live:
            _fail(FailureReason.UNSUPPORTED)
        try:
            return call()
        except BaseException as error:  # reason: recorded and re-raised by the reader after resolve()
            if self.failure is None:
                self.failure = error
            raise

    def main_module(self) -> ModuleSpan:
        return self._call(lambda: self._operation.module(self._handle))

    def read(self, address: int, size: int) -> bytes:
        return self._call(lambda: self._operation.read(self._handle, address, size))


def _resolve(operation: _Operation, handle: ProcessHandle) -> ReadPlan:
    """Run the reviewed resolver with a one-call view; a failure of the reader's own checks wins."""
    view = _ResolverView(operation, handle)
    try:
        plan = operation.probe.resolve(operation.expected, view)
    except Exception as error:  # reason: resolver failures must not disclose private addresses
        if view.failure is None:
            _preserve_interruption(error)
            raise _ObservationFailed(FailureReason.UNSUPPORTED) from None
        plan = None
    finally:
        view.live = False
    if view.failure is not None:
        raise view.failure
    if not isinstance(plan, ReadPlan):
        _fail(FailureReason.UNSUPPORTED)
    return plan


def _values(decoded: Mapping[str, Scalar], fields: tuple[str, ...], limit: int) -> tuple[tuple[str, Scalar], ...]:
    if set(decoded) != set(fields):
        _fail(FailureReason.DECODE_FAILED)
    values: list[tuple[str, Scalar]] = []
    for name in fields:
        value = decoded[name]
        if type(value) is str:
            if len(value.encode("utf-8")) > limit:
                _fail(FailureReason.DECODE_FAILED)
        elif type(value) is int:
            if not -(1 << 63) <= value < 1 << 63:
                _fail(FailureReason.DECODE_FAILED)
        elif value is not None and type(value) is not bool:
            _fail(FailureReason.DECODE_FAILED)
        values.append((name, value))
    return tuple(values)


class ProcessMemoryReader:
    """Run reviewed queries; failed closes remain owned until an explicit cleanup retry."""

    def __init__(self, provider: ProcessProvider, *, clock: Callable[[], float] = time.perf_counter) -> None:
        self._provider = provider
        self._clock = clock
        self._pending: list[ProcessHandle] = []
        self._cleanup_inflight = 0
        self._cleanup_lock = threading.Lock()

    @property
    def pending_cleanup(self) -> bool:
        with self._cleanup_lock:
            return bool(self._pending or self._cleanup_inflight)

    def _close(self, handle: ProcessHandle) -> bool:
        try:
            handle.close()
        except BaseException as error:  # reason: retain failed ownership even when cleanup is interrupted
            with self._cleanup_lock:
                self._pending.append(handle)
            _preserve_interruption(error)
            if not isinstance(error, Exception):
                raise
            return False
        return True

    def close_pending(self) -> bool:
        """Retry only retained failed handles; simultaneous readers keep their own live handles."""
        with self._cleanup_lock:
            pending, self._pending = self._pending, []
            self._cleanup_inflight += len(pending)
        success = True
        try:
            for index, handle in enumerate(pending):
                try:
                    success = self._close(handle) and success
                except BaseException:  # reason: retain remaining handles before propagating interruption
                    with self._cleanup_lock:
                        self._pending.extend(pending[index + 1:])
                    raise
        finally:
            with self._cleanup_lock:
                self._cleanup_inflight -= len(pending)
        return success and not self.pending_cleanup

    def observe(self, expected: ProcessIdentity, probe: ReviewedProbe, fields: tuple[str, ...], *,
                target_id: str, checkpoint: Callable[[], None] = cancellation_checkpoint,
                poll: Callable[[], None] | None = None) -> ObservationResult:
        """Query semantic fields under a host-reviewed probe and the runtime's live checkpoint.

        ``poll`` may replace the checkpoint between identity and region queries, where a full one can be
        a durable write; the checkpoint itself still runs before the target is opened, before every read
        of its memory, before the bytes are decoded and before a result is returned.
        """
        selected = tuple(fields)
        if not _allows_fields(selected, probe.fields):
            return ObservationFailure(FailureReason.SCOPE_DENIED)
        _identifier(target_id)
        if not _reviewed_for(expected, probe):
            return ObservationFailure(FailureReason.UNSUPPORTED)
        started = self._clock()
        operation = _Operation(expected, probe, checkpoint, self._clock, started + probe.timeout,
                               poll or checkpoint)
        handle: ProcessHandle | None = None
        retired = True
        result: ObservationResult
        try:
            operation.authorize()
            handle = _provider_call(lambda: self._provider.open_readonly(expected))
            result = self._collect(handle, operation, selected, target_id, started)
        except _ObservationFailed as error:
            result = ObservationFailure(error.reason)
        finally:
            if handle is not None:
                retired = self._close(handle)
        if not retired:
            return ObservationFailure(FailureReason.CLEANUP_FAILED, retired=False)
        if isinstance(result, Observation):
            try:
                operation.authorize()
            except _ObservationFailed as error:
                return ObservationFailure(error.reason)
        return result

    def _collect(self, handle: ProcessHandle, operation: _Operation, fields: tuple[str, ...],
                 target_id: str, started: float) -> Observation:
        operation.identity(handle)
        probe = operation.probe
        plan = _resolve(operation, handle)
        operation.check()
        before: bytes | None = None
        if plan.sequence_address is not None:
            before = operation.read(handle, plan.sequence_address, 8)
            if int.from_bytes(before, "little") % 2:
                _fail(FailureReason.INCONSISTENT_SNAPSHOT)
        raw = b"".join(operation.read(handle, address, size)
                       for address, size in ((plan.address, plan.size), *plan.parts))
        if plan.sequence_address is not None:
            if operation.read(handle, plan.sequence_address, 8) != before:
                _fail(FailureReason.INCONSISTENT_SNAPSHOT)
        operation.authorize()
        try:
            values = _values(probe.decode(raw, fields), fields, probe.max_value_bytes)
        except Exception as error:  # reason: decoder failures must not disclose captured bytes
            _preserve_interruption(error)
            raise _ObservationFailed(FailureReason.DECODE_FAILED) from None
        operation.check()
        operation.identity(handle)
        return Observation(uuid4().hex, target_id, operation.expected.digest, probe.probe_id, probe.schema_version,
                           started, operation.clock(), values,
                           "sequence_checked" if before is not None else "best_effort",
                           operation.bytes_read, operation.regions_read,
                           revision=int.from_bytes(before, "little") if before is not None else None)
