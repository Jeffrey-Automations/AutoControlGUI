"""Frames read from inside a program the session launched, when Windows composes no picture of it.

A window created while the user's session is locked, or one on a hidden desktop, is never composed, so
``PrintWindow`` returns nothing for a program that draws through the GPU, although the program keeps
drawing (measured: an OpenGL loop's ``glReadPixels`` read every frame right while the session was
locked). ``native/ac_frame_hook_<arch>.dll`` (built from ``ac_frame_hook.c`` by
``scripts/build_frame_hook.py``, for 64-bit and 32-bit programs) is then loaded into that program
(``_inject``) and copies one frame when asked, just before the program hands it to Windows: OpenGL
through ``SwapBuffers``, Direct3D 9 through its ``Present`` functions, Direct3D 11 and 12 through the
swap chain's ``Present``. A Vulkan program calls its driver through pointers no wrapper reaches, so a
Vulkan layer (``_vk_layer``) is enabled in every program the session launches and answers the same
requests from ``vkQueuePresentKHR``. HDR frames are converted to 8 bits inside the program.

Only a program held in the session's own job is ever loaded into. A program the session launches gets the
library before it runs a line of its own (:meth:`InsideFrames.launching`), so the hook sees what the
program tells its swap chains from the start (an HDR10 colour space is said once, early); any other
program of the job gets it when a picture of it comes back blank, or at once on a hidden desktop when it
has a GPU API loaded (there Windows pictures such a window white or not at all). The request and the
frame pass through a section only this user's processes can open. ``AUTOCONTROL_NO_FRAME_HOOK=1`` turns
all of it off.
"""
import ctypes
import os
import struct
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Set, Tuple

from je_auto_control.utils.background_desktop import _inject
from je_auto_control.utils.background_desktop._picture import DesktopCapture
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

if sys.platform != "win32":
    raise ImportError("the frame hook is Windows'")

NATIVE = Path(__file__).resolve().parent / "native"
LIBRARY = NATIVE / "ac_frame_hook_x64.dll"
#: The frame hook a 32-bit program gets.
LIBRARY_32 = NATIVE / "ac_frame_hook_x86.dll"
#: The frame hook a native ARM64 program gets (hooks by virtual and import tables: ac_hook_portable.c).
LIBRARY_ARM64 = NATIVE / "ac_frame_hook_arm64.dll"
#: The same two libraries on the ARM64 backend, for x64 and x86 programs emulated on ARM64 Windows. Inline
#: hooks rewrite code another thread may be running, and there the emulator then ended a program now and
#: then with an illegal instruction; this backend changes no code.
EMULATED = NATIVE / "emulated"
#: The section's layout, as ``ac_frame_hook.c`` writes it.
HEADER_BYTES = 64
MAX_PIXEL_BYTES = 4096 * 4096 * 4
_MAGIC = 0x4B484641
_FIELDS = struct.Struct("<10i")                      # magic, request, served, window, width, height, stride,
_FORMAT_BGRA, _FORMAT_RGBA = 1, 2                    # format, bottom_up, status
#: Header fields AutoControl writes for a program it started minimized (off-screen mode).
_PARKED_START, _PARK_X, _PARK_Y = 11, 12, 13
#: How long loading may take, and how long a frame may take to come (the program draws it).
LOAD_WAIT_S = 10.0
FRAME_WAIT_S = 3.0
#: How long a hidden desktop's GPU program is given to draw a frame before its window is pictured as before.
TRIAL_WAIT_S = 1.0
#: How often the window is asked to paint again while a frame is awaited (a program that draws only
#: when asked, as Qt does, otherwise never swaps).
REPAINT_EVERY_S = 0.25
_POLL_S = 0.01
#: How long a launched 32-bit program is given to load its kernel32 before the hook is loaded later.
KERNEL32_WAIT_S = 5.0
#: How long a launched 64-bit program is held while the hook sets itself up in it.
EARLY_READY_S = 5.0
_PAGE_READWRITE, _SEC_RESERVE, _MEM_COMMIT = 0x04, 0x04000000, 0x1000
_RDW_INVALIDATE, _RDW_ALLCHILDREN = 0x0001, 0x0080
#: Modules whose presence makes a program draw through the GPU in a way the hook reads.
GPU_MODULES = frozenset({"opengl32.dll", "d3d9.dll", "d3d11.dll", "d3d12.dll", "vulkan-1.dll"})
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
        "VirtualAlloc": (ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_size_t, dword, dword]),
        "OpenProcess": (handle, [dword, bool_, dword]),
        "K32EnumProcessModulesEx": (bool_, [handle, ctypes.c_void_p, dword, ctypes.POINTER(dword), dword]),
        "K32GetModuleBaseNameW": (dword, [handle, wintypes.HMODULE, wintypes.LPWSTR, dword]),
        "CloseHandle": (bool_, [handle]),
    }
    for name, (restype, argtypes) in signatures.items():
        function = getattr(kernel32, name)
        function.restype, function.argtypes = restype, argtypes
    return kernel32


def draws_on_gpu(pid: int) -> bool:
    """Whether a process has loaded a module the hook or the layer reads frames of (OpenGL, Direct3D 9, 11 or
    12, Vulkan), 64-bit or 32-bit."""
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


def library_for(machine: int) -> Path:
    """The frame hook a program of this machine (``_inject.machine_of``) loads. ``AUTOCONTROL_FRAME_HOOK_DIR``
    names a folder whose libraries are taken first (for tests: the ones for emulated programs)."""
    names = {0: LIBRARY.name, _inject.MACHINE_I386: LIBRARY_32.name, _inject.MACHINE_ARM64: LIBRARY_ARM64.name}
    if machine not in names:
        raise BackgroundDesktopError(f"no frame hook for a program of machine {machine:#x}")
    override = os.environ.get("AUTOCONTROL_FRAME_HOOK_DIR", "")
    emulated = machine != _inject.MACHINE_ARM64 and _inject.native_machine() == _inject.MACHINE_ARM64
    for folder in ([Path(override)] if override else []) + ([EMULATED] if emulated else []) + [NATIVE]:
        if (folder / names[machine]).is_file():
            return folder / names[machine]
    raise BackgroundDesktopError(f"the frame hook library {names[machine]} is not built")


class FrameHook:
    """The frame hook of one program, and the section its frames come through.

    The section is reserved, not committed: a program asked for no frame is charged for nothing but the
    header, and the hook commits the pages a frame takes as it writes one.
    """

    def __init__(self, pid: int, load: bool = True) -> None:
        """Make the section and, with ``load``, load the library into ``pid`` and wait until it is ready
        (without, :meth:`load` does it later: a launched program is still suspended)."""
        if not available():
            raise BackgroundDesktopError("frames from inside a program need 64-bit Python and the frame hook library")
        self.pid = pid
        self.loaded = False
        self._kernel32 = _kernel32()
        size = HEADER_BYTES + MAX_PIXEL_BYTES
        self._section = self._kernel32.CreateFileMappingW(wintypes.HANDLE(-1), None, _PAGE_READWRITE | _SEC_RESERVE,
                                                          0, size, f"Local\\AutoControlFrameHook_{pid}")
        if not self._section:
            raise BackgroundDesktopError(f"could not make the frame section (error {ctypes.get_last_error()})")
        self._view = self._kernel32.MapViewOfFile(self._section, 0x0002 | 0x0004, 0, 0, size)
        if not self._view or not self._kernel32.VirtualAlloc(self._view, HEADER_BYTES, _MEM_COMMIT, _PAGE_READWRITE):
            self.close()
            raise BackgroundDesktopError("could not map the frame section")
        if load:
            try:
                self.load()
                self._wait_ready()
            except BaseException:
                self.close()
                raise

    def load(self, kernel32_wait_s: float = 0.0) -> None:
        """Load the frame hook that fits the program's architecture into it. A 32-bit program is found its
        ``LoadLibraryW`` through its own kernel32, which a program just started may still be loading: it
        is waited for up to ``kernel32_wait_s``."""
        machine = _inject.machine_of(self.pid)
        deadline = time.monotonic() + kernel32_wait_s
        while True:
            try:
                _inject.load_library(self.pid, library_for(machine), machine)
                break
            except BackgroundDesktopError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(_POLL_S / 2)
        self.loaded = True

    def _header(self) -> Tuple[int, ...]:
        return _FIELDS.unpack(ctypes.string_at(self._view, _FIELDS.size))

    def park_start(self, x: int, y: int) -> None:
        """Tell the hook the session started this program minimized, to be restored at (x, y) past the
        screens' edge; it does so before OpenGL makes a surface for a window still minimized."""
        self._set(_PARK_X, x)
        self._set(_PARK_Y, y)
        self._set(_PARKED_START, 1)

    def _set(self, index: int, value: int) -> None:
        ctypes.c_int32.from_address(self._view + 4 * index).value = value

    def _wait_ready(self, wait_s: float = LOAD_WAIT_S) -> None:
        deadline = time.monotonic() + wait_s
        while self._header()[0] != _MAGIC:
            if time.monotonic() > deadline:
                raise BackgroundDesktopError(f"the frame hook in process {self.pid} did not start")
            time.sleep(_POLL_S)

    def grab(self, window: int, wait_s: float = FRAME_WAIT_S) -> Optional[Any]:
        """The next frame the program draws for ``window`` as a Pillow RGB image; ``None`` if none came
        (it draws nothing new, or through an API the hook does not read)."""
        from PIL import Image
        if not self.loaded:
            self.load()
        self._wait_ready()
        if not self._served(window, wait_s):
            return None
        _magic, _request, _served, _window, width, height, stride, pixel_format, bottom_up, status = self._header()
        if status != 0 or width <= 0 or height <= 0:
            return None
        pixels = ctypes.string_at(self._view + HEADER_BYTES, stride * height)
        mode = "BGRX" if pixel_format == _FORMAT_BGRA else "RGBX"
        return Image.frombytes("RGB", (width, height), pixels, "raw", mode, stride, -1 if bottom_up else 1)

    def _served(self, window: int, wait_s: float) -> bool:
        """Ask for one frame of ``window`` and wait until the program served it, asking it to repaint now
        and then; ``False`` if it did not within ``wait_s``."""
        request = self._header()[1] + 1
        self._set(3, window & 0xFFFFFFFF if window < 2 ** 31 else window - 2 ** 32)
        self._set(1, request)
        start = time.monotonic()
        repainted = start - REPAINT_EVERY_S
        while self._header()[2] != request:
            now = time.monotonic()
            if now - start > wait_s:
                return False
            if now - repainted >= REPAINT_EVERY_S:
                ask_repaint(window)
                repainted = now
            time.sleep(_POLL_S)
        return True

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


class InsideFrames:
    """The frame hooks one session loaded, by process, and the windows that drew no frame when tried."""

    def __init__(self, in_job: Callable[[int], bool]) -> None:
        """``in_job`` says whether a process is one the session launched (only those are loaded into)."""
        self._in_job = in_job
        self._hooks: Dict[int, FrameHook] = {}
        self._no_frames: Set[int] = set()
        self._modified: Set[int] = set()
        self._only_known = False

    def created(self, pid: int, unmodified: bool) -> None:
        """A program was launched, to stay as it is or not. After one that is, the hook is loaded only into
        programs launched otherwise: any other process may be one it started."""
        if unmodified:
            self._only_known = True
            self._modified.discard(pid)         # the number may have been another program's before
        else:
            self._modified.add(pid)

    def modified(self, pid: int) -> bool:
        """Whether a process was launched with what pictures it (which it hands on to what it starts), or the
        hook was loaded into it later."""
        return pid in self._modified

    def worth_trying(self, window: int, pid: int, picture: DesktopCapture, hidden: bool) -> bool:
        """Whether to ask the program for its frame: the picture is blank, or a hidden desktop's GPU program
        (which Windows pictures white) has not already failed to draw one."""
        if not (available() and environment_allows()) or not self._may_load(pid) or _minimized(window):
            return False                # a minimized program draws nothing to read
        if picture.client_rect[2] <= 0 or picture.client_rect[3] <= 0:
            return False                # no client area (yet) to put a frame in
        if picture.blank:
            return True
        return hidden and window not in self._no_frames and draws_on_gpu(pid)

    def _may_load(self, pid: int) -> bool:
        return self._in_job(pid) and (pid in self._modified or not self._only_known)

    def launching(self, pid: int, park: Optional[Tuple[int, int]] = None) -> None:
        """A program the session is launching, still suspended: make its section, and load the hook into
        a 64-bit program now. The thread that loads it is the program's first to run, so it starts the
        process (its static imports, GPU modules among them, load) and the hook is set up before the
        program's own thread runs a line; the caller resumes the program after this returns. A program of
        another architecture (32-bit, ARM64) has its process started first by a thread of its own
        (``_inject.start_process``)."""
        if not (available() and environment_allows()) or pid in self._hooks:
            return
        try:
            hook = self._hooks[pid] = FrameHook(pid, load=False)
        except BackgroundDesktopError as error:
            autocontrol_logger.info("no frame section for process %s: %s", pid, error)
            return
        if park is not None:
            hook.park_start(*park)
        self._modified.add(pid)
        machine = _inject.machine_of(pid)
        try:
            _inject.start_process(pid, machine)   # another architecture: its kernel32 loads, it stays suspended
            hook.load()
            hook._wait_ready(EARLY_READY_S)
        except BackgroundDesktopError as error:
            autocontrol_logger.info("the frame hook did not set up in process %s before it ran: %s", pid, error)

    def launched(self, pid: int) -> None:
        """The program has been let run: load the hook into it if that could not be done before (as soon
        as its kernel32 is there)."""
        hook = self._hooks.get(pid)
        if hook is None or hook.loaded:
            return
        try:
            hook.load(KERNEL32_WAIT_S)
        except BackgroundDesktopError as error:
            autocontrol_logger.info("the frame hook did not load into process %s at launch: %s", pid, error)

    def fill(self, window: int, pid: int, picture: DesktopCapture) -> Optional[DesktopCapture]:
        """``picture`` with its client area replaced by the frame the program draws, or ``None``."""
        wait_s = FRAME_WAIT_S if picture.blank else TRIAL_WAIT_S
        self._modified.add(pid)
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
