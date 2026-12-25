"""Off-screen sessions of several processes: whose program a window is, and how the user gets the foreground back."""
import os
import subprocess  # nosec B404  # reason: runs this test's own literal scripts
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("off-screen parking is a Windows feature", allow_module_level=True)

from je_auto_control.utils.background_desktop import _jobs, _offscreen, _win32

_SESSION_ELSEWHERE = '''
import subprocess, sys, time
from je_auto_control.utils.background_desktop import _jobs, _win32
job = _jobs.make_job()
program = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
assert _win32.api().kernel32.AssignProcessToJobObject(job, int(program._handle))
print(program.pid, flush=True)
time.sleep(60)
'''


def _ended(pid, seconds=10.0):
    kernel32 = _win32.api().kernel32
    handle = kernel32.OpenProcess(_win32.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return True
    code, end = _win32.wintypes.DWORD(), time.monotonic() + seconds
    try:
        while time.monotonic() < end:
            kernel32.GetExitCodeProcess(handle, _win32.ctypes.byref(code))
            if code.value != _win32.STILL_ACTIVE:
                return True
            time.sleep(0.05)
        return False
    finally:
        kernel32.CloseHandle(handle)


def test_a_program_of_another_processes_session_is_known_and_still_ends_with_it():
    owner = subprocess.Popen([sys.executable, "-c", _SESSION_ELSEWHERE],  # nosec B603  # reason: literal script
                             stdout=subprocess.PIPE, text=True)
    try:
        program = int(owner.stdout.readline())
        assert _jobs.in_a_session(program)
        assert not _jobs.in_a_session(owner.pid)
        assert not _jobs.in_a_session(os.getpid())
    finally:
        owner.kill()                              # as in a crash: nothing closes the job but the system
        owner.communicate()
    assert _ended(program)


def test_every_session_has_a_job_of_its_own():
    kernel32 = _win32.api().kernel32
    first, second = _jobs.make_job(), _jobs.make_job()
    program = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])  # nosec B603  # reason: literal
    try:
        assert kernel32.AssignProcessToJobObject(second, int(program._handle))
        kernel32.TerminateJobObject(first, 1)
        assert program.poll() is None
        assert _jobs.in_a_session(program.pid)
    finally:
        for job in (first, second):
            kernel32.CloseHandle(job)
        program.wait(10)


def test_a_session_without_a_free_name_still_opens(monkeypatch):
    monkeypatch.setattr(_jobs, "MAX_LIMIT", 0)
    job = _jobs.make_job()
    assert job
    _win32.api().kernel32.CloseHandle(job)


def _parker(owner):
    made = object.__new__(_offscreen.WindowParker)
    made._user_foreground, made._thread_id, made.focus_returned = 1, 5, 0
    made.is_member = lambda _pid: False
    made._pid_of = owner.__getitem__
    return made


def test_a_window_another_process_has_not_parked_yet_is_not_the_users(monkeypatch):
    monkeypatch.setattr(_offscreen, "_open_parkers", [])
    monkeypatch.setattr(_offscreen, "_shown_to_the_user", lambda _hwnd: True)
    monkeypatch.setattr(_jobs, "in_a_session", lambda pid: pid == 30)
    parker = _parker({300: 30, 2: 20})
    parker._on_foreground(300)
    assert parker._user_foreground == 1
    parker._on_foreground(2)
    assert parker._user_foreground == 2


def test_the_users_window_is_raised_before_it_is_given_the_foreground(monkeypatch):
    """Windows refuses the foreground to a process that has set it once, unless the window is raised first."""
    asked = []

    class _User32:
        def __getattr__(self, name):
            return lambda *args: asked.append((name, *args)) or 7

    monkeypatch.setattr(_win32, "api", lambda: type("Api", (), {"user32": _User32()})())
    parker = _parker({})
    parker._give_back(300)
    assert asked == [("IsWindow", 1), ("GetWindowThreadProcessId", 300, None), ("AttachThreadInput", 5, 7, True),
                     ("BringWindowToTop", 1), ("SetForegroundWindow", 1), ("AttachThreadInput", 5, 7, False)]
    assert parker.focus_returned == 1
