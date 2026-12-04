"""Frames read from inside a program the session launched, when Windows composes no picture of it.

A window created while the user's session is locked, or one on a hidden desktop, is never composed, so
``PrintWindow`` returns nothing for a program that draws through the GPU, although the program keeps
drawing (measured: an OpenGL loop's ``glReadPixels`` read every frame right while the session was
locked). ``native/ac_frame_hook_x64.dll`` (built from ``ac_frame_hook.c`` by
``scripts/build_frame_hook.py``) is then loaded into that program and copies one frame when asked,
just before the program hands it to Windows: OpenGL through ``SwapBuffers``, Direct3D 11 and 12
through the swap chain's ``Present``. A Vulkan program calls its driver through pointers no wrapper
reaches, so the Vulkan layer ``native/ac_vk_layer_x64.dll`` is enabled for every program the session
launches (:func:`launch_environment`) and answers the same requests from ``vkQueuePresentKHR``.

Only a 64-bit program held in the session's own job is ever loaded into: once a picture came back
blank, or at once on a hidden desktop for a program that has OpenGL or Direct3D 11 loaded (there Windows
pictures such a window white or not at all). The request and the frame pass through a section only this
user's processes can open. ``AUTOCONTROL_NO_FRAME_HOOK=1`` turns all of it off.
"""
import ctypes
import os
import struct
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Set, Tuple

from je_auto_control.utils.background_desktop._picture import DesktopCapture
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

if sys.platform != "win32":
    raise ImportError("the frame hook is Windows'")

NATIVE = Path(__file__).resolve().parent / "native"
LIBRARY = NATIVE / "ac_frame_hook_x64.dll"
#: The Vulkan layer, its manifest (found through VK_ADD_LAYER_PATH, which names the folder) and its name.
LAYER = NATIVE / "ac_vk_layer_x64.dll"
LAYER_MANIFEST = NATIVE / "ac_vk_layer_x64.json"
LAYER_NAME = "VK_LAYER_AUTOCONTROL_frame_hook"
#: The section's layout, as ``ac_frame_hook.c`` writes it.
HEADER_BYTES = 64
MAX_PIXEL_BYTES = 4096 * 4096 * 4
_MAGIC = 0x4B484641
_FIELDS = struct.Struct("<10i")                      # magic, request, served, window, width, height, stride,
_FORMAT_BGRA, _FORMAT_RGBA = 1, 2                    # format, bottom_up, status
#: How long loading may take, and how long a frame may take to come (the program draws it).
LOAD_WAIT_S = 10.0
FRAME_WAIT_S = 3.0
#: How long a hidden desktop's GPU program is given to draw a frame before its window is pictured as before.
TRIAL_WAIT_S = 1.0
#: How often the window is asked to paint again while a frame is awaited (a program that draws only
#: when asked, as Qt does, otherwise never swaps).
REPAINT_EVERY_S = 0.25
_POLL_S = 0.01
_RDW_INVALIDATE, _RDW_ALLCHILDREN = 0x0001, 0x0080
#: Modules whose presence makes a program draw through the GPU in a way the hook reads.
GPU_MODULES = frozenset({"opengl32.dll", "d3d11.dll", "d3d12.dll", "vulkan-1.dll"})
_ACCESS = 0x0002 | 0x0008 | 0x0010 | 0x0020 | 0x0400 | 0x00100000   # create thread, VM op/read/write, query, sync
_QUERY_AND_READ = 0x0400 | 0x0010   # PROCESS_QUERY_INFORMATION, PROCESS_VM_READ
_LIST_MODULES_ALL = 0x03
_MAX_MODULES = 1024


def _kernel32() -> Any:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, dword, bool_ = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    signatures = {
        "CreateFileMappingW": (handle, [handle, ctypes.c_void_p, dword, dword, dword, wintypes.LPCWSTR]),
        "MapViewOfFile": (ctypes.c_void_p, [handle, dword, dword, dword, ctypes.c_size_t]),
        "UnmapViewOfFile": (bool_, [ctypes.c_void_p]),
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
        "K32EnumProcessModulesEx": (bool_, [handle, ctypes.c_void_p, dword, ctypes.POINTER(dword), dword]),
        "K32GetModuleBaseNameW": (dword, [handle, wintypes.HMODULE, wintypes.LPWSTR, dword]),
        "CloseHandle": (bool_, [handle]),
    }
    for name, (restype, argtypes) in signatures.items():
        function = getattr(kernel32, name)
        function.restype, function.argtypes = restype, argtypes
    return kernel32


def draws_on_gpu(pid: int) -> bool:
    """Whether a process has loaded a module the hook reads frames of (OpenGL or Direct3D 11)."""
    kernel32 = _kernel32()
    process = kernel32.OpenProcess(_QUERY_AND_READ, False, pid)
    if not process:
        return False
    try:
        modules = (wintypes.HMODULE * _MAX_MODULES)()
        needed = wintypes.DWORD()
        if not kernel32.K32EnumProcessModulesEx(process, modules, ctypes.sizeof(modules), ctypes.byref(needed),
                                                _LIST_MODULES_ALL):
            return False
        name = ctypes.create_unicode_buffer(260)
        for module in modules[:min(needed.value // ctypes.sizeof(wintypes.HMODULE), _MAX_MODULES)]:
            if kernel32.K32GetModuleBaseNameW(process, module, name, 260) and name.value.lower() in GPU_MODULES:
                return True
        return False
    finally:
        kernel32.CloseHandle(process)


def ask_repaint(window: int) -> None:
    """Ask a window and its children to paint again (a posted invalidation: nothing waits on it)."""
    user32 = ctypes.WinDLL("user32")
    user32.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.HANDLE, wintypes.UINT]
    user32.RedrawWindow(window, None, None, _RDW_INVALIDATE | _RDW_ALLCHILDREN)


def _minimized(window: int) -> bool:
    user32 = ctypes.WinDLL("user32")
    user32.IsIconic.argtypes = [wintypes.HWND]
    return bool(user32.IsIconic(window))


def available() -> bool:
    """Whether frames can be read from inside programs here: a 64-bit Python and the library shipped."""
    return sys.maxsize > 2 ** 32 and LIBRARY.is_file()


class FrameHook:
    """The frame hook loaded into one program, and the section its frames come through."""

    def __init__(self, pid: int) -> None:
        """Make the section, load the library into ``pid`` and wait until it is ready."""
        if not available():
            raise BackgroundDesktopError("frames from inside a program need 64-bit Python and the frame hook library")
        self.pid = pid
        self._kernel32 = _kernel32()
        size = HEADER_BYTES + MAX_PIXEL_BYTES
        self._section = self._kernel32.CreateFileMappingW(wintypes.HANDLE(-1), None, 0x04, 0, size,
                                                          f"Local\\AutoControlFrameHook_{pid}")
        if not self._section:
            raise BackgroundDesktopError(f"could not make the frame section (error {ctypes.get_last_error()})")
        self._view = self._kernel32.MapViewOfFile(self._section, 0x0002 | 0x0004, 0, 0, size)
        if not self._view:
            self.close()
            raise BackgroundDesktopError("could not map the frame section")
        try:
            self._load()
            self._wait_ready()
        except BaseException:
            self.close()
            raise

    def _header(self) -> Tuple[int, ...]:
        return _FIELDS.unpack(ctypes.string_at(self._view, _FIELDS.size))

    def _set(self, index: int, value: int) -> None:
        ctypes.c_int32.from_address(self._view + 4 * index).value = value

    def _load(self) -> None:
        """Load the library into the program with a thread of its own running ``LoadLibraryW``."""
        kernel32 = self._kernel32
        process = kernel32.OpenProcess(_ACCESS, False, self.pid)
        if not process:
            raise BackgroundDesktopError(f"could not open process {self.pid} (error {ctypes.get_last_error()})")
        try:
            machine, native = wintypes.USHORT(), wintypes.USHORT()
            if kernel32.IsWow64Process2(process, ctypes.byref(machine), ctypes.byref(native)) and machine.value:
                raise BackgroundDesktopError(f"process {self.pid} is 32-bit: frames come only from 64-bit programs")
            path = ctypes.create_unicode_buffer(str(LIBRARY))
            size = ctypes.sizeof(path)
            remote = kernel32.VirtualAllocEx(process, None, size, 0x1000 | 0x2000, 0x04)
            if not remote:
                raise BackgroundDesktopError("could not reserve memory in the program")
            try:
                kernel32.WriteProcessMemory(process, remote, path, size, None)
                load = kernel32.GetProcAddress(kernel32.GetModuleHandleW("kernel32.dll"), b"LoadLibraryW")
                thread = kernel32.CreateRemoteThread(process, None, 0, load, remote, 0, None)
                if not thread:
                    raise BackgroundDesktopError(f"could not start the loader in process {self.pid} "
                                                 f"(error {ctypes.get_last_error()})")
                # Whether it loaded is told by the ready mark it writes (_wait_ready): the thread's exit code
                # is only the low half of the module's address, which can be 0 for a loaded module.
                kernel32.WaitForSingleObject(thread, int(LOAD_WAIT_S * 1000))
                kernel32.CloseHandle(thread)
            finally:
                kernel32.VirtualFreeEx(process, remote, 0, 0x8000)
        finally:
            kernel32.CloseHandle(process)

    def _wait_ready(self) -> None:
        deadline = time.monotonic() + LOAD_WAIT_S
        while self._header()[0] != _MAGIC:
            if time.monotonic() > deadline:
                raise BackgroundDesktopError(f"the frame hook in process {self.pid} did not start")
            time.sleep(_POLL_S)

    def grab(self, window: int, wait_s: float = FRAME_WAIT_S) -> Optional[Any]:
        """The next frame the program draws for ``window`` as a Pillow RGB image; ``None`` if none came
        (it draws nothing new, or through an API the hook does not read)."""
        from PIL import Image
        request = self._header()[1] + 1
        self._set(3, window & 0xFFFFFFFF if window < 2 ** 31 else window - 2 ** 32)
        self._set(1, request)
        start = time.monotonic()
        repainted = start - REPAINT_EVERY_S
        while self._header()[2] != request:
            now = time.monotonic()
            if now - start > wait_s:
                return None
            if now - repainted >= REPAINT_EVERY_S:
                ask_repaint(window)
                repainted = now
            time.sleep(_POLL_S)
        _magic, _request, _served, _window, width, height, stride, pixel_format, bottom_up, status = self._header()
        if status != 0 or width <= 0 or height <= 0:
            return None
        pixels = ctypes.string_at(self._view + HEADER_BYTES, stride * height)
        mode = "BGRX" if pixel_format == _FORMAT_BGRA else "RGBX"
        return Image.frombytes("RGB", (width, height), pixels, "raw", mode, stride, -1 if bottom_up else 1)

    def close(self) -> None:
        """Let go of the section (the library stays in the program, idle, until it ends with the session)."""
        if getattr(self, "_view", None):
            self._kernel32.UnmapViewOfFile(self._view)
            self._view = None
        if getattr(self, "_section", None):
            self._kernel32.CloseHandle(self._section)
            self._section = None


def environment_allows() -> bool:
    """``AUTOCONTROL_NO_FRAME_HOOK=1`` turns frames from inside programs off."""
    return os.environ.get("AUTOCONTROL_NO_FRAME_HOOK", "") != "1"


def _joined(base: Mapping[str, str], name: str, value: str, separator: str) -> str:
    present = base.get(name, "")
    return f"{present}{separator}{value}" if present else value


def launch_environment(base: Mapping[str, str]) -> Optional[Dict[str, str]]:
    """The environment a launched program gets so the Vulkan loader enables the layer in it, or ``None``
    (inherit as it is) when the layer is not shipped or frames from inside programs are turned off.

    The loader takes the layer's folder from ``VK_ADD_LAYER_PATH`` and enables it by name through
    ``VK_LOADER_LAYERS_ENABLE`` (and ``VK_INSTANCE_LAYERS`` for loaders older than 1.3.234). Nothing is
    registered on the machine: only programs started with this environment load it.
    """
    if not (available() and LAYER.is_file() and LAYER_MANIFEST.is_file() and environment_allows()):
        return None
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


class InsideFrames:
    """The frame hooks one session loaded, by process, and the windows that drew no frame when tried."""

    def __init__(self, in_job: Callable[[int], bool]) -> None:
        """``in_job`` says whether a process is one the session launched (only those are loaded into)."""
        self._in_job = in_job
        self._hooks: Dict[int, FrameHook] = {}
        self._no_frames: Set[int] = set()

    def worth_trying(self, window: int, pid: int, picture: DesktopCapture, hidden: bool) -> bool:
        """Whether to ask the program for its frame: the picture is blank, or a hidden desktop's GPU program
        (which Windows pictures white) has not already failed to draw one."""
        if not (available() and environment_allows()) or not self._in_job(pid) or _minimized(window):
            return False                # a minimized program draws nothing to read
        if picture.client_rect[2] <= 0 or picture.client_rect[3] <= 0:
            return False                # no client area (yet) to put a frame in
        if picture.blank:
            return True
        return hidden and window not in self._no_frames and draws_on_gpu(pid)

    def fill(self, window: int, pid: int, picture: DesktopCapture) -> Optional[DesktopCapture]:
        """``picture`` with its client area replaced by the frame the program draws, or ``None``."""
        wait_s = FRAME_WAIT_S if picture.blank else TRIAL_WAIT_S
        try:
            hook = self._hooks.get(pid)
            if hook is None:
                hook = self._hooks[pid] = FrameHook(pid)
            frame = hook.grab(window, wait_s)
        except BackgroundDesktopError as error:
            autocontrol_logger.info("no frame from inside process %s: %s", pid, error)
            self._no_frames.add(window)
            return None
        if frame is None:
            self._no_frames.add(window)
            return None
        self._no_frames.discard(window)
        x, y, width, height = picture.client_rect
        image = picture.image.copy()
        image.paste(frame if frame.size == (width, height) else frame.resize((width, height)), (x, y))
        # The program drew this frame: even one of a single colour is no window that failed to paint.
        return DesktopCapture(window=picture.window, image=image, rect=picture.rect,
                              client_rect=picture.client_rect, blank=False)

    def close(self) -> None:
        """Let go of every section (the programs end with the session's job)."""
        for hook in self._hooks.values():
            hook.close()
        self._hooks = {}
