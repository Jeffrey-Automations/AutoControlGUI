"""Load a library into a 64-bit or a 32-bit program, from this (64-bit) Python.

A thread of the program's own is started at ``LoadLibraryW`` with the library's path as its argument.
For a program of this Python's own architecture that is the address of this process's ``LoadLibraryW``:
system DLLs sit at the same address in every process of a boot. A 32-bit program, or on ARM64 Windows
one of the other architecture, has a kernel32 of its own, so its base is looked up among the program's
modules and ``LoadLibraryW``'s place is read from the export table in the program's memory. Not from a
file: a 32-bit program's DLLs come from ``SysWOW64`` on x64 Windows and from ``SyChpe32`` on ARM64
Windows, and System32's ARM64X images show an emulated x64 program a different table than a native one.

A program of another architecture launched suspended has no kernel32 yet, only its ntdll mapped. To load
the library before the program runs, :func:`start_process` first runs a thread of the program's own at
that ntdll's ``RtlExitUserThread``: being the program's first thread to run, it starts the process (its
kernel32 and static imports load) and ends; the library is then loaded as above while the program's own
thread is still suspended.
"""
import ctypes
import os
import struct
import sys
from ctypes import wintypes
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Tuple

from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

if sys.platform != "win32":
    raise ImportError("loading a library into a program is Windows'")

#: What IsWow64Process2 says a 32-bit x86 program is.
MACHINE_I386 = 0x014C
#: A native ARM64 program, on ARM64 Windows (where an x64 program is emulated and not WOW64 either).
MACHINE_ARM64 = 0xAA64
_PROCESS_MACHINE_TYPE_INFO = 9
_ACCESS = 0x0002 | 0x0008 | 0x0010 | 0x0020 | 0x0400 | 0x00100000   # create thread, VM op/read/write, query, sync
_COMMIT_RESERVE, _READ_WRITE, _RELEASE = 0x1000 | 0x2000, 0x04, 0x8000
_LIST_MODULES_32BIT = 0x01
_MAX_MODULES = 1024
_PE32, _PE32_PLUS = 0x10B, 0x20B
LOAD_WAIT_MS = 10_000
_MEM_IMAGE = 0x1000000
_FOUR_GB = 1 << 32
_KERNEL32 = "kernel32.dll"
_NO_LIMIT = 1 << 47
_LIST_MODULES_ALL = 0x03


@dataclass(frozen=True)
class _Foreign:
    """What a program of another architecture calls its machine in memory, and how its modules are listed."""

    header: int
    module_list: int
    address_limit: int


#: The architectures reached through their own system DLLs when they are not this Python's own.
_FOREIGN = {MACHINE_I386: _Foreign(MACHINE_I386, _LIST_MODULES_32BIT, _FOUR_GB),
            MACHINE_ARM64: _Foreign(MACHINE_ARM64, _LIST_MODULES_ALL, _NO_LIMIT),
            0: _Foreign(0x8664, _LIST_MODULES_ALL, _NO_LIMIT)}


def _kernel32() -> Any:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, dword, bool_ = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    signatures = {
        "OpenProcess": (handle, [dword, bool_, dword]),
        "IsWow64Process2": (bool_, [handle, ctypes.POINTER(wintypes.USHORT), ctypes.POINTER(wintypes.USHORT)]),
        "VirtualAllocEx": (ctypes.c_void_p, [handle, ctypes.c_void_p, ctypes.c_size_t, dword, dword]),
        "VirtualFreeEx": (bool_, [handle, ctypes.c_void_p, ctypes.c_size_t, dword]),
        "WriteProcessMemory": (bool_, [handle, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                       ctypes.POINTER(ctypes.c_size_t)]),
        "ReadProcessMemory": (bool_, [handle, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                      ctypes.POINTER(ctypes.c_size_t)]),
        "GetModuleHandleW": (wintypes.HMODULE, [wintypes.LPCWSTR]),
        "GetProcAddress": (ctypes.c_void_p, [wintypes.HMODULE, ctypes.c_char_p]),
        "CreateRemoteThread": (handle, [handle, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p,
                                        dword, ctypes.POINTER(dword)]),
        "WaitForSingleObject": (dword, [handle, dword]),
        "CloseHandle": (bool_, [handle]),
        "K32EnumProcessModulesEx": (bool_, [handle, ctypes.c_void_p, dword, ctypes.POINTER(dword), dword]),
        "K32GetModuleBaseNameW": (dword, [handle, ctypes.c_void_p, wintypes.LPWSTR, dword]),
        "K32GetMappedFileNameW": (dword, [handle, ctypes.c_void_p, wintypes.LPWSTR, dword]),
        "VirtualQueryEx": (ctypes.c_size_t, [handle, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]),
        "GetProcessInformation": (bool_, [handle, ctypes.c_int, ctypes.c_void_p, dword]),
    }
    for name, (restype, argtypes) in signatures.items():
        function = getattr(kernel32, name)
        function.restype, function.argtypes = restype, argtypes
    return kernel32


class _ProcessMachine(ctypes.Structure):
    _fields_ = [("machine", wintypes.USHORT), ("reserved", wintypes.USHORT), ("attributes", wintypes.DWORD)]


def native_machine() -> int:
    """The machine Windows itself runs on, also when this Python is emulated on it; 0 if unknown."""
    kernel32 = _kernel32()
    machine, native = wintypes.USHORT(), wintypes.USHORT()
    if not kernel32.IsWow64Process2(kernel32.GetCurrentProcess(), ctypes.byref(machine), ctypes.byref(native)):
        return 0
    return int(native.value)


def machine_of(pid: int) -> int:
    """The program's machine: 0 for a 64-bit x64 program (native, or emulated on ARM64 Windows),
    ``MACHINE_I386`` for a 32-bit x86 one, ``MACHINE_ARM64`` for a native ARM64 one; -1 if unknown."""
    kernel32 = _kernel32()
    process = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return -1
    try:
        machine, native = wintypes.USHORT(), wintypes.USHORT()
        if not kernel32.IsWow64Process2(process, ctypes.byref(machine), ctypes.byref(native)):
            return -1
        if machine.value or native.value != MACHINE_ARM64:
            return int(machine.value)
        info = _ProcessMachine()       # ARM64 Windows: an ARM64 program, or an x64 one under emulation
        if not kernel32.GetProcessInformation(process, _PROCESS_MACHINE_TYPE_INFO, ctypes.byref(info),
                                              ctypes.sizeof(info)):
            return -1
        return MACHINE_ARM64 if info.machine == MACHINE_ARM64 else 0
    finally:
        kernel32.CloseHandle(process)


_IMAGE_MACHINES = {0x8664: 0, MACHINE_I386: MACHINE_I386, MACHINE_ARM64: MACHINE_ARM64}


def image_machine(path: Optional[str]) -> int:
    """The machine an executable is built for, as :func:`machine_of` names it (0, the x64 family, when the
    file cannot be read: an ARM64EC or ARM64X executable says x64 here too, and runs with x64's DLLs)."""
    try:
        with open(path or "", "rb") as image:
            head = image.read(4096)
        header = struct.unpack_from("<I", head, 0x3C)[0]
        if head[header:header + 4] != b"PE\0\0":
            return 0
        return _IMAGE_MACHINES.get(struct.unpack_from("<H", head, header + 4)[0], 0)
    except (OSError, struct.error):
        return 0


def _export_directory(head: bytes) -> Tuple[int, int]:
    """Where an image's export table is, from its first bytes: ``(relative address, size)``."""
    try:
        header = struct.unpack_from("<I", head, 0x3C)[0]
        magic = struct.unpack_from("<H", head, header + 24)[0]
        if head[header:header + 4] == b"PE\0\0" and magic in (_PE32, _PE32_PLUS):
            address, size = struct.unpack_from("<II", head, header + 24 + (96 if magic == _PE32 else 112))
            return int(address), int(size)
    except struct.error:
        pass
    raise BackgroundDesktopError("not a PE image")


def export_rva(image: bytes, name: str) -> int:
    """The relative address of an exported function in a PE file's bytes (32-bit or 64-bit)."""
    exports, exports_size = _export_directory(image)
    header = struct.unpack_from("<I", image, 0x3C)[0]
    sections = struct.unpack_from("<H", image, header + 6)[0]
    table = header + 24 + struct.unpack_from("<H", image, header + 20)[0]

    def offset(rva: int) -> int:
        for index in range(sections):
            size, address, raw_size, raw = struct.unpack_from("<IIII", image, table + 40 * index + 8)
            if address <= rva < address + max(size, raw_size):
                return rva - address + raw
        raise BackgroundDesktopError(f"address {rva:#x} is in no section")

    start = offset(exports)
    return _find_export(image[start:start + exports_size], exports, name)


def _find_export(table: bytes, exports: int, name: str) -> int:
    """The relative address of ``name`` in an export table that starts at the relative address ``exports``."""
    wanted = name.encode("ascii")
    try:
        count = struct.unpack_from("<I", table, 24)[0]
        functions, names, ordinals = (at - exports for at in struct.unpack_from("<III", table, 28))
        for index in range(count):
            name_at = struct.unpack_from("<I", table, names + 4 * index)[0] - exports
            if table[name_at:table.index(b"\0", name_at)] != wanted:
                continue
            ordinal = struct.unpack_from("<H", table, ordinals + 2 * index)[0]
            rva = int(struct.unpack_from("<I", table, functions + 4 * ordinal)[0])
            if exports <= rva < exports + len(table):
                raise BackgroundDesktopError(f"{name} is forwarded elsewhere")
            return rva
    except (struct.error, ValueError) as error:
        raise BackgroundDesktopError(f"the export table cannot be read: {error}") from error
    raise BackgroundDesktopError(f"{name} is not exported")


def _read(kernel32: Any, process: Any, address: int, size: int) -> bytes:
    """``size`` bytes of the program's memory; ``b""`` when they are not all readable."""
    data, done = ctypes.create_string_buffer(size), ctypes.c_size_t()
    if not kernel32.ReadProcessMemory(process, address, data, size, ctypes.byref(done)) or done.value != size:
        return b""
    return data.raw


def _export_in(kernel32: Any, process: Any, base: int, name: str) -> int:
    """The address of ``name`` in the module the program has at ``base``."""
    exports, size = _export_directory(_read(kernel32, process, base, 4096))
    return base + _find_export(_read(kernel32, process, base + exports, size), exports, name)


def _module_base(kernel32: Any, process: Any, module_name: str, flags: int) -> Optional[int]:
    modules = (ctypes.c_void_p * _MAX_MODULES)()
    needed = wintypes.DWORD()
    if not kernel32.K32EnumProcessModulesEx(process, modules, ctypes.sizeof(modules), ctypes.byref(needed), flags):
        return None
    name = ctypes.create_unicode_buffer(260)
    for module in modules[:min(needed.value // ctypes.sizeof(ctypes.c_void_p), _MAX_MODULES)]:
        if module and kernel32.K32GetModuleBaseNameW(process, module, name, 260) \
                and name.value.lower() == module_name:
            return int(module)
    return None


@lru_cache(maxsize=1)
def host_machine() -> int:
    """This Python's own machine, as :func:`machine_of` names it."""
    return machine_of(os.getpid())


def _load_library_address(kernel32: Any, process: Any, machine: int) -> int:
    """Where ``LoadLibraryW`` is in the program."""
    if machine == host_machine():
        return int(kernel32.GetProcAddress(kernel32.GetModuleHandleW(_KERNEL32), b"LoadLibraryW"))
    foreign = _FOREIGN.get(machine)
    if foreign is None:
        raise BackgroundDesktopError(f"a program of machine {machine:#x} cannot be reached from this Python")
    base = _module_base(kernel32, process, _KERNEL32, foreign.module_list)
    if base is None:
        raise BackgroundDesktopError("the program has no kernel32 loaded yet")
    return _export_in(kernel32, process, base, "LoadLibraryW")


class _MemoryInfo(ctypes.Structure):
    _fields_ = [("base", ctypes.c_void_p), ("allocation_base", ctypes.c_void_p), ("allocation_protect", wintypes.DWORD),
                ("partition", wintypes.WORD), ("size", ctypes.c_size_t), ("state", wintypes.DWORD),
                ("protect", wintypes.DWORD), ("type", wintypes.DWORD)]


def _ntdll_base(kernel32: Any, process: Any, foreign: _Foreign) -> Optional[int]:
    """Where the program's own ntdll is mapped, found among its image mappings (a process not started yet
    has no module list to ask). A 32-bit program has the system's as well, built for another machine."""
    info, name, address = _MemoryInfo(), ctypes.create_unicode_buffer(520), 0
    while address < foreign.address_limit \
            and kernel32.VirtualQueryEx(process, address, ctypes.byref(info), ctypes.sizeof(info)):
        if info.type == _MEM_IMAGE and info.allocation_base == info.base \
                and kernel32.K32GetMappedFileNameW(process, info.base, name, 520) \
                and name.value.lower().endswith("\\ntdll.dll") \
                and _header_machine(_read(kernel32, process, info.base, 4096)) == foreign.header:
            return int(info.base)
        address = (info.base or 0) + max(int(info.size), 0x1000)
    return None


def _header_machine(head: bytes) -> int:
    try:
        return int(struct.unpack_from("<H", head, struct.unpack_from("<I", head, 0x3C)[0] + 4)[0])
    except struct.error:
        return -1


def _run_thread(kernel32: Any, process: Any, start: int, argument: Optional[int], what: str) -> None:
    thread = kernel32.CreateRemoteThread(process, None, 0, start, argument, 0, None)
    if not thread:
        raise BackgroundDesktopError(f"could not start {what} (error {ctypes.get_last_error()})")
    kernel32.WaitForSingleObject(thread, LOAD_WAIT_MS)
    kernel32.CloseHandle(thread)


def start_process(pid: int, machine: int) -> None:
    """Start a suspended program's process (not its own thread) when it is of another architecture than
    this Python: a thread of its own runs at its ntdll's ``RtlExitUserThread``, which the process start
    runs before, and ends. A program of this Python's own architecture needs none."""
    foreign = _FOREIGN.get(machine) if machine != host_machine() else None
    if foreign is None:
        return
    kernel32 = _kernel32()
    process = kernel32.OpenProcess(_ACCESS, False, pid)
    if not process:
        raise BackgroundDesktopError(f"could not open process {pid} (error {ctypes.get_last_error()})")
    try:
        base = _ntdll_base(kernel32, process, foreign)
        if base is None:
            raise BackgroundDesktopError("the program has no ntdll of its own mapped")
        start = _export_in(kernel32, process, base, "RtlExitUserThread")
        _run_thread(kernel32, process, start, 0, f"the process of program {pid}")
    finally:
        kernel32.CloseHandle(process)


def load_library(pid: int, library: Path, machine: int) -> None:
    """Load ``library`` into the program with a thread of its own running ``LoadLibraryW``. Whether it took
    is for the library to say (the thread's exit code is only half of a 64-bit module's address)."""
    kernel32 = _kernel32()
    process = kernel32.OpenProcess(_ACCESS, False, pid)
    if not process:
        raise BackgroundDesktopError(f"could not open process {pid} (error {ctypes.get_last_error()})")
    try:
        start = _load_library_address(kernel32, process, machine)
        path = ctypes.create_unicode_buffer(str(library))
        size = ctypes.sizeof(path)
        remote = kernel32.VirtualAllocEx(process, None, size, _COMMIT_RESERVE, _READ_WRITE)
        if not remote:
            raise BackgroundDesktopError("could not reserve memory in the program")
        try:
            kernel32.WriteProcessMemory(process, remote, path, size, None)
            _run_thread(kernel32, process, start, remote, f"the loader in process {pid}")
        finally:
            kernel32.VirtualFreeEx(process, remote, 0, _RELEASE)
    finally:
        kernel32.CloseHandle(process)
