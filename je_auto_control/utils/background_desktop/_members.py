"""The processes of a background desktop's job: who they are, what they run, and who started them."""
import ctypes
import sys
from ctypes import wintypes
from typing import Any, Dict, Iterable, List, Optional, Set

if sys.platform != "win32":
    raise ImportError("background desktops need Windows")

from je_auto_control.utils.background_desktop import _win32
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

_BASIC_PROCESS_ID_LIST = 3
_MOST_MEMBERS = 4096
_SNAPSHOT_PROCESSES = 0x2
_PATH_CHARACTERS = 32768


class _ProcessEntry(ctypes.Structure):
    """PROCESSENTRY32W."""

    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260)]


class _ProcessIds(ctypes.Structure):
    """JOBOBJECT_BASIC_PROCESS_ID_LIST with room for more processes than a session has."""

    _fields_ = [("assigned", wintypes.DWORD), ("listed", wintypes.DWORD), ("ids", ctypes.c_size_t * _MOST_MEMBERS)]


def job_members(job: Any) -> List[int]:
    """The process numbers in a job, whoever started them; none for a job already closed."""
    if not job:                                         # a null job would mean the caller's own
        return []
    found = _ProcessIds()
    if not _win32.api().kernel32.QueryInformationJobObject(job, _BASIC_PROCESS_ID_LIST, ctypes.byref(found),
                                                           ctypes.sizeof(found), None):
        raise BackgroundDesktopError(f"the desktop's programs could not be listed (error {_win32.last_error()})")
    return [int(pid) for pid in found.ids[:found.listed]]


def image_path(pid: int) -> Optional[str]:
    """The executable a process runs, or ``None`` when it has ended or cannot be asked."""
    kernel32 = _win32.api().kernel32
    handle = kernel32.OpenProcess(_win32.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    path, length = ctypes.create_unicode_buffer(_PATH_CHARACTERS), wintypes.DWORD(_PATH_CHARACTERS)
    try:
        return path.value if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)) else None
    finally:
        kernel32.CloseHandle(handle)


def _parents() -> Dict[int, int]:
    """Every process's parent, by number."""
    kernel32 = _win32.api().kernel32
    snapshot = kernel32.CreateToolhelp32Snapshot(_SNAPSHOT_PROCESSES, 0)
    if snapshot in (None, 0, ctypes.c_void_p(-1).value):
        raise BackgroundDesktopError(f"the running programs could not be listed (error {_win32.last_error()})")
    entry, found = _ProcessEntry(), {}
    entry.dwSize = ctypes.sizeof(entry)
    try:
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return found


def line_of(pid: int, parents: Optional[Dict[int, int]] = None) -> List[int]:
    """A process, the one that started it, the one that started that, and so on; ended ones by number only."""
    parents = _parents() if parents is None else parents
    line = [pid]
    while (parent := parents.get(line[-1])) and parent not in line:
        line.append(parent)
    return line


def started_by(program: int, members: Iterable[int], parents: Optional[Dict[int, int]] = None) -> Set[int]:
    """Those of ``members`` that ``program`` started, directly or through others of them."""
    members = set(members)
    parents = _parents() if parents is None else parents
    family = {program}
    while True:
        more = {pid for pid in members - family if parents.get(pid) in family}
        if not more:
            return family - {program}
        family |= more
