"""Temporary folders of background desktops (browser profiles, state pages), and those a killed owner left."""
import os
import re
import shutil
import sys
import tempfile
import threading

#: What a folder holds, as its name says after ``autocontrol-``; the maker's process number follows.
KINDS = ("chromium", "state", "control")
_NAMED = re.compile(rf"^autocontrol-(?:{'|'.join(KINDS)})-(\d+)-")
_swept = threading.Event()
_ACCESS_DENIED = 5


def process_running(pid: int) -> bool:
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
    """Delete the folders whose owner no longer runs: it was killed before it could."""
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        named = _NAMED.match(name)
        if named is not None and not process_running(int(named.group(1))):
            shutil.rmtree(os.path.join(folder, name), ignore_errors=True)


def new_folder(kind: str) -> str:
    """A fresh folder only this user can open, named after this process; the first also clears dead owners' away."""
    if not _swept.is_set():
        _swept.set()
        _sweep(tempfile.gettempdir())
    return tempfile.mkdtemp(prefix=f"autocontrol-{kind}-{os.getpid()}-")
