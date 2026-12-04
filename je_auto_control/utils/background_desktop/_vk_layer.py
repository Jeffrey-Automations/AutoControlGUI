"""The Vulkan layer a background desktop enables in the programs it launches.

A Vulkan program calls its driver through function pointers it asked the loader for, which no wrapper
of the frame hook reaches; the loader's own way in is a layer. ``native/ac_vk_layer_<arch>.dll``
(``VK_LAYER_AUTOCONTROL_frame_hook``, manifests ``ac_vk_layer_x64.json`` and ``ac_vk_layer_x86.json``,
which the loader tells apart by ``library_arch``) answers the frame hook's requests from
``vkQueuePresentKHR``.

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
#: Each manifest and the registry view a loader of its architecture reads.
MANIFESTS: List[Tuple[Path, str]] = [(NATIVE / "ac_vk_layer_x64.json", "64"), (NATIVE / "ac_vk_layer_x86.json", "32")]
REGISTRY_KEY = r"SOFTWARE\Khronos\Vulkan\ExplicitLayers"
_TOKEN_QUERY, _TOKEN_ELEVATION = 0x0008, 20

_lock = threading.Lock()
_holders = 0
_added: List[Tuple[str, str]] = []                   # (view, manifest path) entries this process wrote


def shipped() -> bool:
    """Whether the layer and its manifests are here."""
    return LAYER.is_file() and all(manifest.is_file() for manifest, _view in MANIFESTS)


def _joined(base: Mapping[str, str], name: str, value: str, separator: str) -> str:
    present = base.get(name, "")
    return f"{present}{separator}{value}" if present else value


def launch_environment(base: Mapping[str, str]) -> Dict[str, str]:
    """``base`` with the layer named and its folder added, for a program a session launches."""
    environment = dict(base)
    environment["VK_ADD_LAYER_PATH"] = _joined(base, "VK_ADD_LAYER_PATH", str(NATIVE), os.pathsep)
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


def _register(winreg: Any) -> None:
    for manifest, view in MANIFESTS:
        access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE | _view_flag(winreg, view)
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, REGISTRY_KEY, 0, access) as key:
            try:
                winreg.QueryValueEx(key, str(manifest))
            except FileNotFoundError:
                winreg.SetValueEx(key, str(manifest), 0, winreg.REG_DWORD, 0)
                _added.append((view, str(manifest)))


def _unregister(winreg: Any) -> None:
    while _added:
        view, manifest = _added.pop()
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REGISTRY_KEY, 0,
                                winreg.KEY_SET_VALUE | _view_flag(winreg, view)) as key:
                winreg.DeleteValue(key, manifest)
        except OSError as error:
            autocontrol_logger.warning("could not remove the Vulkan layer's registry entry %s: %s", manifest, error)


def hold() -> bool:
    """Make the layer reachable for an elevated session's programs; ``True`` when the caller must
    :func:`release` it. A session that is not elevated needs nothing: the environment suffices."""
    global _holders
    if not elevated():
        return False
    import winreg
    with _lock:
        if _holders == 0:
            try:
                _register(winreg)
            except OSError as error:
                autocontrol_logger.warning("could not list the Vulkan layer for elevated programs: %s", error)
                return False
        _holders += 1
    return True


def release() -> None:
    """Undo one :func:`hold`; the last one removes the entries this process added."""
    global _holders
    import winreg
    with _lock:
        _holders = max(_holders - 1, 0)
        if _holders == 0:
            _unregister(winreg)


def environment_for_launch(base: Mapping[str, str], allowed: bool) -> Optional[Dict[str, str]]:
    """The environment a launched program gets, or ``None`` to inherit ``base`` as it is (the layer is not
    shipped, or frames from inside programs are turned off)."""
    if not (allowed and shipped()):
        return None
    return launch_environment(base)
