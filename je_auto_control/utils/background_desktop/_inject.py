"""Load a library into a 64-bit or a 32-bit program, from this (64-bit) Python.

A thread of the program's own is started at ``LoadLibraryW`` with the library's path as its argument.
For a 64-bit program that is the address of this process's ``LoadLibraryW``: system DLLs sit at the same
address in every process of a boot. A 32-bit program has a kernel32 of its own (``SysWOW64``), so its
base is looked up among the program's 32-bit modules and ``LoadLibraryW``'s place is read from that
file's export table.

A 32-bit program launched suspended has no kernel32 yet, only its 32-bit ntdll mapped. To load the
library before the program runs, :func:`start_process` first runs a thread of the program's own at that
ntdll's ``RtlExitUserThread``: being the program's first thread to run, it starts the process (its
kernel32 and static imports load) and ends; the library is then loaded as above while the program's
own thread is still suspended.
"""
import ctypes
import os
import struct
import sys
from ctypes import wintypes
from pathlib import Path
from typing import Any, Optional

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
_WOW64_NTDLL = "\\syswow64\\ntdll.dll"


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


def export_rva(image: bytes, name: str) -> int:
    """The relative address of an exported function in a PE file's bytes (32-bit or 64-bit)."""
    header = struct.unpack_from("<I", image, 0x3C)[0]
    sections = struct.unpack_from("<H", image, header + 6)[0]
    optional_size = struct.unpack_from("<H", image, header + 20)[0]
    magic = struct.unpack_from("<H", image, header + 24)[0]
    if magic not in (_PE32, _PE32_PLUS):
        raise BackgroundDesktopError("not a PE image")
    directory = header + 24 + (96 if magic == _PE32 else 112)
    exports, exports_size = struct.unpack_from("<II", image, directory)
    table = header + 24 + optional_size

    def offset(rva: int) -> int:
        for index in range(sections):
            size, address, raw_size, raw = struct.unpack_from("<IIII", image, table + 40 * index + 8)
            if address <= rva < address + max(size, raw_size):
                return rva - address + raw
        raise BackgroundDesktopError(f"address {rva:#x} is in no section")

    directory_at = offset(exports)
    count = struct.unpack_from("<I", image, directory_at + 24)[0]
    functions, names, ordinals = struct.unpack_from("<III", image, directory_at + 28)
    wanted = name.encode("ascii")
    for index in range(count):
        name_at = offset(struct.unpack_from("<I", image, offset(names) + 4 * index)[0])
        if image[name_at:image.index(b"\0", name_at)] != wanted:
            continue
        ordinal = struct.unpack_from("<H", image, offset(ordinals) + 2 * index)[0]
        rva = struct.unpack_from("<I", image, offset(functions) + 4 * ordinal)[0]
        if exports <= rva < exports + exports_size:
            raise BackgroundDesktopError(f"{name} is forwarded elsewhere")
        return rva
    raise BackgroundDesktopError(f"{name} is not exported")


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


def _load_library_address(kernel32: Any, process: Any, machine: int) -> int:
    """Where ``LoadLibraryW`` is in the program."""
    if machine != MACHINE_I386:
        return int(kernel32.GetProcAddress(kernel32.GetModuleHandleW("kernel32.dll"), b"LoadLibraryW"))
    base = _module_base(kernel32, process, "kernel32.dll", _LIST_MODULES_32BIT)
    if base is None:
        raise BackgroundDesktopError("the 32-bit program has no kernel32 loaded yet")
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "SysWOW64" / "kernel32.dll"
    return base + export_rva(system.read_bytes(), "LoadLibraryW")


class _MemoryInfo(ctypes.Structure):
    _fields_ = [("base", ctypes.c_void_p), ("allocation_base", ctypes.c_void_p), ("allocation_protect", wintypes.DWORD),
                ("partition", wintypes.WORD), ("size", ctypes.c_size_t), ("state", wintypes.DWORD),
                ("protect", wintypes.DWORD), ("type", wintypes.DWORD)]


def _wow64_ntdll_base(kernel32: Any, process: Any) -> Optional[int]:
    """Where the program's 32-bit ntdll is mapped, found among its image mappings below 4 GB (a process
    not started yet has no module list to ask)."""
    info, name, address = _MemoryInfo(), ctypes.create_unicode_buffer(520), 0
    while address < _FOUR_GB and kernel32.VirtualQueryEx(process, address, ctypes.byref(info), ctypes.sizeof(info)):
        if info.type == _MEM_IMAGE and info.allocation_base == info.base \
                and kernel32.K32GetMappedFileNameW(process, info.base, name, 520) \
                and name.value.lower().endswith(_WOW64_NTDLL):
            return int(info.base)
        address = (info.base or 0) + max(int(info.size), 0x1000)
    return None


def _run_thread(kernel32: Any, process: Any, start: int, argument: Optional[int], what: str) -> None:
    thread = kernel32.CreateRemoteThread(process, None, 0, start, argument, 0, None)
    if not thread:
        raise BackgroundDesktopError(f"could not start {what} (error {ctypes.get_last_error()})")
    kernel32.WaitForSingleObject(thread, LOAD_WAIT_MS)
    kernel32.CloseHandle(thread)


def start_process(pid: int) -> None:
    """Start a suspended 32-bit program's process (not its own thread): a thread of its own runs at its
    32-bit ``RtlExitUserThread``, which the process start runs before, and ends."""
    kernel32 = _kernel32()
    process = kernel32.OpenProcess(_ACCESS, False, pid)
    if not process:
        raise BackgroundDesktopError(f"could not open process {pid} (error {ctypes.get_last_error()})")
    try:
        base = _wow64_ntdll_base(kernel32, process)
        if base is None:
            raise BackgroundDesktopError("the 32-bit program has no 32-bit ntdll mapped")
        system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "SysWOW64" / "ntdll.dll"
        _run_thread(kernel32, process, base + export_rva(system.read_bytes(), "RtlExitUserThread"), 0,
                    f"the process of program {pid}")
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
