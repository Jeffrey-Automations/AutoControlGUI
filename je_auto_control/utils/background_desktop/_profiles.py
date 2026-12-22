"""Chromium profile folders made for background desktops, and the ones a killed process left behind."""
import os
import re
import shutil
import sys
import tempfile
import threading

_PREFIX = "autocontrol-chromium-"
_NAMED = re.compile(rf"^{_PREFIX}(\d+)-")
_swept = threading.Event()
_ACCESS_DENIED = 5


def _running(pid: int) -> bool:
    """Whether a process by that number runs; unsure counts as running."""
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except OSError:
            return True
        return True
    from ctypes import byref, wintypes
    from je_auto_control.utils.background_desktop import _win32
    kernel32 = _win32.api().kernel32
    handle = kernel32.OpenProcess(_win32.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return _win32.last_error() == _ACCESS_DENIED
    code = wintypes.DWORD()
    try:
        return not kernel32.GetExitCodeProcess(handle, byref(code)) or code.value == _win32.STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _sweep(folder: str) -> None:
    """Delete the profiles whose owner no longer runs: it was killed before it could."""
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        named = _NAMED.match(name)
        if named is not None and not _running(int(named.group(1))):
            shutil.rmtree(os.path.join(folder, name), ignore_errors=True)


def new_profile() -> str:
    """A fresh profile folder named after this process; the first one also clears dead processes' away."""
    if not _swept.is_set():
        _swept.set()
        _sweep(tempfile.gettempdir())
    return tempfile.mkdtemp(prefix=f"{_PREFIX}{os.getpid()}-")
