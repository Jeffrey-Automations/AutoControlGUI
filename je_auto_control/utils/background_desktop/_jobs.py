"""The job object that holds a background desktop's programs, under a name other processes can ask about.

Closing the job ends everything launched in it. Its name lets a session of another process tell that a
program is a session's and not the user's: a program is in its job before it runs, so the answer is right
from its first window on, wherever that window is at the moment.
"""
import ctypes
import sys
from ctypes import wintypes
from typing import Any

if sys.platform != "win32":
    raise ImportError("background desktops need Windows")

from je_auto_control.utils.background_desktop import _win32
from je_auto_control.utils.background_desktop._slots import MAX_LIMIT
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

_ALREADY_EXISTS = 183
_JOB_OBJECT_QUERY = 0x0004


def _name(number: int) -> str:
    return f"Local\\je_auto_control.background_desktop.{number}"


def _new_job() -> Any:
    """An empty job under the first name nobody holds; without a name when every one is held."""
    kernel32 = _win32.api().kernel32
    for number in range(MAX_LIMIT):
        job = kernel32.CreateJobObjectW(None, _name(number))
        if job and _win32.last_error() != _ALREADY_EXISTS:
            return job
        if job:                                          # another session's: never keep its job open
            kernel32.CloseHandle(job)
    autocontrol_logger.warning("this background desktop has no name other processes could know its programs by")
    return kernel32.CreateJobObjectW(None, None)


def make_job() -> Any:
    """A job whose programs end when its handle closes, however this process ends."""
    kernel32 = _win32.api().kernel32
    job = _new_job()
    if not job:
        raise BackgroundDesktopError(f"CreateJobObjectW failed (error {_win32.last_error()})")
    limits = _win32.ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = _win32.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not kernel32.SetInformationJobObject(job, _win32.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                                            ctypes.byref(limits), ctypes.sizeof(limits)):
        error = _win32.last_error()
        kernel32.CloseHandle(job)
        raise BackgroundDesktopError(f"SetInformationJobObject failed (error {error})")
    return job


def in_a_session(pid: int) -> bool:
    """Whether a process was launched on a background desktop, by whatever process opened that desktop.

    Each job is open here only while it is asked: one kept open would outlive its owner's crash, and its
    programs with it.
    """
    kernel32 = _win32.api().kernel32
    process = kernel32.OpenProcess(_win32.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        return False
    try:
        return any(_holds(_name(number), process) for number in range(MAX_LIMIT))
    finally:
        kernel32.CloseHandle(process)


def _holds(name: str, process: Any) -> bool:
    kernel32 = _win32.api().kernel32
    job = kernel32.OpenJobObjectW(_JOB_OBJECT_QUERY, False, name)
    if not job:                                          # and a null job would mean "any job at all"
        return False
    member = wintypes.BOOL(False)
    try:
        return bool(kernel32.IsProcessInJob(process, job, ctypes.byref(member)) and member.value)
    finally:
        kernel32.CloseHandle(job)
