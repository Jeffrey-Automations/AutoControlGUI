"""Bounded handle and working-set stability checks for repeated background cycles."""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
import sys
from typing import Callable

from .models import FailureReason, MemoryObservationError


@dataclass(frozen=True)
class ResourceSample:
    """Single read-only process handle and memory reading."""

    handle_count: int
    working_set_bytes: int


@dataclass(frozen=True)
class ResourceStabilityReport:
    """Bounded summary across repeated background operation cycles."""

    cycles: int
    initial_handles: int
    final_handles: int
    max_handle_delta: int
    initial_working_set: int
    final_working_set: int
    max_working_set_delta: int
    passed: bool
    reason: str


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_uint32),
        ("PageFaultCount", ctypes.c_uint32),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def native_resource_sample() -> ResourceSample:
    """Measure the current process handle count and working set on Windows."""
    if sys.platform != "win32":
        raise MemoryObservationError(FailureReason.UNSUPPORTED)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.GetProcessHandleCount.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    kernel32.GetProcessHandleCount.restype = ctypes.c_int
    psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_ProcessMemoryCounters), ctypes.c_uint32,
    ]
    psapi.GetProcessMemoryInfo.restype = ctypes.c_int

    handle = kernel32.GetCurrentProcess()
    handles = ctypes.c_uint32(0)
    if not kernel32.GetProcessHandleCount(handle, ctypes.byref(handles)):
        raise MemoryObservationError(FailureReason.UNREADABLE_REGION)
    counters = _ProcessMemoryCounters(cb=ctypes.sizeof(_ProcessMemoryCounters))
    if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        raise MemoryObservationError(FailureReason.UNREADABLE_REGION)
    return ResourceSample(int(handles.value), int(counters.WorkingSetSize))


def _validate_bounds(cycles: int, warmup: int, max_handle_growth: int,
                     max_working_set_growth: int) -> None:
    if (type(cycles) is not int or not 1 <= cycles <= 10000
            or type(warmup) is not int or not 0 <= warmup <= 100):
        raise MemoryObservationError(FailureReason.BUDGET_EXCEEDED)
    if (type(max_handle_growth) is not int or max_handle_growth < 0
            or type(max_working_set_growth) is not int or max_working_set_growth < 0):
        raise MemoryObservationError(FailureReason.UNSUPPORTED)


def measure_resource_stability(
    cycles: int,
    step: Callable[[int], None],
    *,
    warmup: int = 1,
    max_handle_growth: int = 8,
    max_working_set_growth: int = 16 << 20,
    probe: Callable[[], ResourceSample] | None = None,
    checkpoint: Callable[[], None] = lambda: None,
) -> ResourceStabilityReport:
    """Run bounded cycles and verify handle count and working set stay within ceilings."""
    _validate_bounds(cycles, warmup, max_handle_growth, max_working_set_growth)
    sampler = native_resource_sample if probe is None else probe
    for index in range(warmup):
        checkpoint()
        step(-1 - index)
    baseline = sampler()
    max_handle_delta = 0
    max_memory_delta = 0
    latest = baseline
    for index in range(cycles):
        checkpoint()
        step(index)
        latest = sampler()
        max_handle_delta = max(max_handle_delta, latest.handle_count - baseline.handle_count)
        max_memory_delta = max(max_memory_delta, latest.working_set_bytes - baseline.working_set_bytes)
    passed, reason = _evaluate(max_handle_delta, max_memory_delta,
                               max_handle_growth, max_working_set_growth)
    return ResourceStabilityReport(
        cycles=cycles,
        initial_handles=baseline.handle_count,
        final_handles=latest.handle_count,
        max_handle_delta=max_handle_delta,
        initial_working_set=baseline.working_set_bytes,
        final_working_set=latest.working_set_bytes,
        max_working_set_delta=max_memory_delta,
        passed=passed,
        reason=reason,
    )


def _evaluate(handle_delta: int, memory_delta: int,
              max_handles: int, max_memory: int) -> tuple[bool, str]:
    if handle_delta > max_handles:
        return False, "handle_growth_exceeded"
    if memory_delta > max_memory:
        return False, "working_set_growth_exceeded"
    return True, "within_bounds"
