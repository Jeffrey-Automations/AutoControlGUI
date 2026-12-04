"""The Vulkan layer a background desktop enables in the programs it launches.

A Vulkan program calls its driver through function pointers it asked the loader for, which no wrapper
of the frame hook reaches; the loader's own way in is a layer. ``native/ac_vk_layer_<arch>.dll``
(``VK_LAYER_AUTOCONTROL_frame_hook``, manifests ``ac_vk_layer_x64.json`` and ``ac_vk_layer_x86.json``,
which the loader tells apart by ``library_arch``) answers the frame hook's requests from
``vkQueuePresentKHR``.

A native ARM64 program gets the ARM64 build, whose manifest is in ``native/arm64/``: the loaders of x64
and ARM64 programs both take a ``library_arch`` of "64", so each family has a folder of its own, chosen
from the program's executable as it is launched.

It is an explicit layer: nothing loads it unless it is named. Every program a session launches gets an
environment that names it (``VK_LOADER_LAYERS_ENABLE``, and ``VK_INSTANCE_LAYERS`` for older loaders)
and says where it is (``VK_ADD_LAYER_PATH``); nothing is registered on the machine. An elevated program
is the exception: the loader ignores layer paths from the environment there (it still honours the names),
and a program a session launches is elevated exactly when this Python is. Then the manifests are listed
under ``HKLM\\SOFTWARE\\Khronos\\Vulkan\\ExplicitLayers`` (the 32-bit one in the 32-bit registry view)
while a session holds them, and the entries this process added are removed when the last one closes.
"""
import ctypes
import os
import sys
import threading
from ctypes import wintypes
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from je_auto_control.utils.logging.logging_instance import autocontrol_logger

if sys.platform != "win32":
    raise ImportError("the Vulkan layer is Windows'")

NATIVE = Path(__file__).resolve().parent / "native"
LAYER_NAME = "VK_LAYER_AUTOCONTROL_frame_hook"
LAYER = NATIVE / "ac_vk_layer_x64.dll"
#: Each manifest and the registry view a loader of its architecture reads (x64 and x86 programs).
MANIFESTS: List[Tuple[Path, str]] = [(NATIVE / "ac_vk_layer_x64.json", "64"), (NATIVE / "ac_vk_layer_x86.json", "32")]
#: The folder and manifest a native ARM64 program's loader is given instead.
ARM64_FOLDER = NATIVE / "arm64"
ARM64_MANIFESTS: List[Tuple[Path, str]] = [(ARM64_FOLDER / "ac_vk_layer_arm64.json", "64")]
_ARM64 = 0xAA64
REGISTRY_KEY = r"SOFTWARE\Khronos\Vulkan\ExplicitLayers"
_TOKEN_QUERY, _TOKEN_ELEVATION = 0x0008, 20

_lock = threading.Lock()
_holders: Dict[bool, int] = {}                       # holds by family (True: ARM64)
_added: Dict[bool, List[Tuple[str, str]]] = {}       # (view, manifest path) entries this process wrote


def shipped() -> bool:
    """Whether the layer and its manifests are here."""
    return LAYER.is_file() and all(manifest.is_file() for manifest, _view in MANIFESTS)


def _joined(base: Mapping[str, str], name: str, value: str, separator: str) -> str:
    present = base.get(name, "")
    return f"{present}{separator}{value}" if present else value


def _family(machine: int) -> bool:
    return machine == _ARM64


def manifests_for(machine: int) -> List[Tuple[Path, str]]:
    """The manifests a program of this machine (``_inject.machine_of``) takes the layer from."""
    return ARM64_MANIFESTS if _family(machine) else MANIFESTS


def launch_environment(base: Mapping[str, str], machine: int = 0) -> Dict[str, str]:
    """``base`` with the layer named and its folder added, for a program a session launches."""
    folder = ARM64_FOLDER if _family(machine) else NATIVE
    environment = dict(base)
    environment["VK_ADD_LAYER_PATH"] = _joined(base, "VK_ADD_LAYER_PATH", str(folder), os.pathsep)
    environment["VK_LOADER_LAYERS_ENABLE"] = _joined(base, "VK_LOADER_LAYERS_ENABLE", LAYER_NAME, ",")
    environment["VK_INSTANCE_LAYERS"] = _joined(base, "VK_INSTANCE_LAYERS", LAYER_NAME, os.pathsep)
    return environment


def environment_block(environment: Mapping[str, str]) -> Any:
    """A Unicode environment block for ``CreateProcessW``: sorted ``name=value`` strings, each ended by a
    NUL, and one more NUL after the last."""
    entries = sorted(environment.items(), key=lambda item: item[0].upper())
    text = "".join(f"{name}={value}\0" for name, value in entries if name and "=" not in name) + "\0"
    return ctypes.create_unicode_buffer(text, len(text))


def elevated() -> bool:
    """Whether this process runs elevated (and so does every program it launches)."""
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD)]
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        return False
    try:
        value, size = wintypes.DWORD(), wintypes.DWORD()
        if not advapi32.GetTokenInformation(token, _TOKEN_ELEVATION, ctypes.byref(value), ctypes.sizeof(value),
                                            ctypes.byref(size)):
            return False
        return bool(value.value)
    finally:
        kernel32.CloseHandle(token)


def _view_flag(winreg: Any, view: str) -> int:
    return winreg.KEY_WOW64_64KEY if view == "64" else winreg.KEY_WOW64_32KEY


def _register(winreg: Any, arm64: bool) -> None:
    added = _added.setdefault(arm64, [])
    for manifest, view in (ARM64_MANIFESTS if arm64 else MANIFESTS):
        access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE | _view_flag(winreg, view)
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, REGISTRY_KEY, 0, access) as key:
            try:
                winreg.QueryValueEx(key, str(manifest))
            except FileNotFoundError:
                winreg.SetValueEx(key, str(manifest), 0, winreg.REG_DWORD, 0)
                added.append((view, str(manifest)))


def _unregister(winreg: Any, arm64: bool) -> None:
    added = _added.get(arm64, [])
    while added:
        view, manifest = added.pop()
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REGISTRY_KEY, 0,
                                winreg.KEY_SET_VALUE | _view_flag(winreg, view)) as key:
                winreg.DeleteValue(key, manifest)
        except OSError as error:
            autocontrol_logger.warning("could not remove the Vulkan layer's registry entry %s: %s", manifest, error)


def hold(machine: int = 0) -> bool:
    """Make the layer reachable for an elevated session's programs of this machine's family; ``True`` when
    the caller must :func:`release` it. A session that is not elevated needs nothing: the environment
    suffices. (On ARM64 Windows the x64 and the ARM64 manifest are both read from the 64-bit view, so an
    elevated session that runs both kinds at once lists both, and a loader may take the other one.)"""
    arm64 = _family(machine)
    if not elevated():
        return False
    import winreg
    with _lock:
        if _holders.get(arm64, 0) == 0:
            try:
                _register(winreg, arm64)
            except OSError as error:
                autocontrol_logger.warning("could not list the Vulkan layer for elevated programs: %s", error)
                return False
        _holders[arm64] = _holders.get(arm64, 0) + 1
    return True


def release(machine: int = 0) -> None:
    """Undo one :func:`hold`; the last one of a family removes the entries this process added for it."""
    arm64 = _family(machine)
    import winreg
    with _lock:
        _holders[arm64] = max(_holders.get(arm64, 0) - 1, 0)
        if _holders[arm64] == 0:
            _unregister(winreg, arm64)


def environment_for_launch(base: Mapping[str, str], allowed: bool, machine: int = 0) -> Optional[Dict[str, str]]:
    """The environment a launched program of this machine gets, or ``None`` to inherit ``base`` as it is
    (the layer is not shipped for it, or frames from inside programs are turned off)."""
    if not (allowed and shipped() and all(manifest.is_file() for manifest, _view in manifests_for(machine))):
        return None
    return launch_environment(base, machine)
