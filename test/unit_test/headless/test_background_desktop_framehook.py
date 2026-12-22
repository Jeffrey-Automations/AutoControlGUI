"""Frames read from inside a program the background desktop launched (Windows only)."""
import ctypes
import os
import platform
import struct
import subprocess  # nosec B404  # reason: compiles the test targets with MSVC from fixed arguments
import sys
import threading
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the frame hook is a Windows feature")

_GREEN = 200
_GL_TARGET = '''
"""A DPI-unaware window cleared by OpenGL to one colour, drawn through ctypes' SwapBuffers (no import)."""
import ctypes, sys, time
from ctypes import wintypes
u, g, gl = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("opengl32")
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u.DefWindowProcW.restype = ctypes.c_ssize_t
proc = WNDPROC(lambda h, m, w, p: u.DefWindowProcW(h, m, w, p))
class WndClass(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", WNDPROC), ("extra", ctypes.c_int), ("wextra", ctypes.c_int),
                ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON), ("cursor", wintypes.HANDLE),
                ("brush", wintypes.HBRUSH), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]
u.RegisterClassW(ctypes.byref(WndClass(0x20, proc, 0, 0, None, None, None, None, None, "acFrameHookTest")))
u.CreateWindowExW.restype = wintypes.HWND
u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                              wintypes.DWORD] + [ctypes.c_int] * 4 \\
    + [wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
hwnd = u.CreateWindowExW(0, "acFrameHookTest", "ac-frame-hook-test", 0x10CF0000, 100, 100, 320, 240,
                         None, None, None, None)
u.GetDC.restype, u.GetDC.argtypes = wintypes.HDC, [wintypes.HWND]
dc = u.GetDC(hwnd)
class Pfd(ctypes.Structure):
    _fields_ = [("size", wintypes.WORD), ("version", wintypes.WORD), ("flags", wintypes.DWORD),
                ("pixel_type", ctypes.c_ubyte), ("colour_bits", ctypes.c_ubyte)] \\
        + [(f"r{i}", ctypes.c_ubyte) for i in range(13)] \\
        + [("depth", ctypes.c_ubyte), ("stencil", ctypes.c_ubyte), ("aux", ctypes.c_ubyte), ("layer", ctypes.c_ubyte),
           ("reserved", ctypes.c_ubyte),
           ("mask", wintypes.DWORD), ("visible", wintypes.DWORD), ("damage", wintypes.DWORD)]
pfd = Pfd(); pfd.size = ctypes.sizeof(pfd); pfd.version = 1; pfd.flags = 0x4 | 0x20 | 0x1; pfd.colour_bits = 32
g.ChoosePixelFormat.argtypes = [wintypes.HDC, ctypes.c_void_p]
g.SetPixelFormat.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_void_p]
g.SetPixelFormat(dc, g.ChoosePixelFormat(dc, ctypes.byref(pfd)), ctypes.byref(pfd))
gl.wglCreateContext.restype, gl.wglCreateContext.argtypes = wintypes.HANDLE, [wintypes.HDC]
gl.wglMakeCurrent.argtypes = [wintypes.HDC, wintypes.HANDLE]
gl.wglMakeCurrent(dc, gl.wglCreateContext(dc))
gl.glClearColor.argtypes = [ctypes.c_float] * 4
g.SwapBuffers.argtypes = [wintypes.HDC]
u.ShowWindow(hwnd, 4)
message, end = wintypes.MSG(), time.time() + float(sys.argv[1])
while time.time() < end:
    while u.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
        u.TranslateMessage(ctypes.byref(message)); u.DispatchMessageW(ctypes.byref(message))
    gl.glClearColor(25 / 255, GREEN / 255, 153 / 255, 1.0)
    gl.glClear(0x4000)
    g.SwapBuffers(dc)
    time.sleep(0.05)
'''.replace("GREEN", str(_GREEN))


@pytest.fixture
def framehook(monkeypatch):
    from je_auto_control.utils.background_desktop import _framehook
    monkeypatch.setattr(_framehook, "ask_repaint", lambda window: None)
    return _framehook


def _picture(blank: bool):
    from PIL import Image
    from je_auto_control.utils.background_desktop._picture import DesktopCapture
    return DesktopCapture(window=1, image=Image.new("RGB", (40, 30), "white"), rect=(0, 0, 40, 30),
                          client_rect=(2, 5, 36, 23), blank=blank)


def test_the_hook_is_tried_only_for_programs_of_the_session(framehook, monkeypatch):
    monkeypatch.setattr(framehook, "available", lambda: True)
    monkeypatch.setattr(framehook, "_minimized", lambda window: False)
    monkeypatch.setattr(framehook, "draws_on_gpu", lambda pid: pid == 7)
    inside = framehook.InsideFrames(in_job=lambda pid: pid != 9)
    assert inside.worth_trying(1, 5, _picture(blank=True), hidden=False)
    assert not inside.worth_trying(1, 9, _picture(blank=True), hidden=False)      # not launched by the session
    assert not inside.worth_trying(1, 5, _picture(blank=False), hidden=True)      # draws through GDI
    assert inside.worth_trying(1, 7, _picture(blank=False), hidden=True)          # a GPU program, hidden desktop
    assert not inside.worth_trying(1, 7, _picture(blank=False), hidden=False)     # composed: the picture is right
    monkeypatch.setenv("AUTOCONTROL_NO_FRAME_HOOK", "1")
    assert not inside.worth_trying(1, 5, _picture(blank=True), hidden=False)


def test_a_window_that_drew_no_frame_is_not_tried_again_unless_blank(framehook, monkeypatch):
    monkeypatch.setattr(framehook, "available", lambda: True)
    monkeypatch.setattr(framehook, "_minimized", lambda window: False)
    monkeypatch.setattr(framehook, "draws_on_gpu", lambda pid: True)

    class Silent:
        def __init__(self, pid):
            self.pid = pid

        def grab(self, window, wait_s):
            return None

        def close(self):
            pass

    monkeypatch.setattr(framehook, "FrameHook", Silent)
    inside = framehook.InsideFrames(in_job=lambda pid: True)
    assert inside.fill(1, 5, _picture(blank=False)) is None
    assert not inside.worth_trying(1, 5, _picture(blank=False), hidden=True)
    assert inside.worth_trying(1, 5, _picture(blank=True), hidden=True)


def _ready_hook(framehook, view):
    """A FrameHook over a buffer standing in for the section, its library loaded and ready."""
    hook = object.__new__(framehook.FrameHook)
    hook._view, hook.pid, hook.loaded = ctypes.addressof(view), 1, True
    struct.pack_into("<i", view, 0, framehook._MAGIC)
    return hook


def test_a_served_frame_is_read_upright_and_pasted_over_the_client_area(framehook, monkeypatch):
    view = ctypes.create_string_buffer(framehook.HEADER_BYTES + 4 * 4 * 3)
    hook = _ready_hook(framehook, view)

    def serve():
        time.sleep(0.05)
        request = struct.unpack_from("<i", view, 4)[0]
        rows = [bytes([0, 0, 255, 0]) * 4, bytes([0, 255, 0, 0]) * 4, bytes([255, 0, 0, 0]) * 4]   # BGRX, bottom up
        view[framehook.HEADER_BYTES:framehook.HEADER_BYTES + 48] = b"".join(rows)
        struct.pack_into("<6i", view, 16, 4, 3, 16, 1, 1, 0)       # width, height, stride, BGRA, bottom-up, ok
        struct.pack_into("<i", view, 8, request)

    threading.Thread(target=serve).start()
    frame = hook.grab(0x1234, wait_s=2.0)
    assert frame.size == (4, 3)
    assert [frame.getpixel((0, y)) for y in range(3)] == [(0, 0, 255), (0, 255, 0), (255, 0, 0)]
    assert struct.unpack_from("<i", view, 12)[0] == 0x1234                # the window asked for

    class Served:
        def __init__(self, pid):
            pass

        def grab(self, window, wait_s):
            return frame

    monkeypatch.setattr(framehook, "FrameHook", Served)
    filled = framehook.InsideFrames(in_job=lambda pid: True).fill(1, 5, _picture(blank=True))
    assert not filled.blank
    assert filled.image.size == (40, 30)
    assert filled.image.getpixel((0, 0)) == (255, 255, 255)              # the frame outside the client area
    assert filled.image.getpixel((20, 5)) == (0, 0, 255)                 # the frame's top row, scaled in


def test_a_frame_that_never_comes_is_none(framehook):
    view = ctypes.create_string_buffer(framehook.HEADER_BYTES + 16)
    hook = _ready_hook(framehook, view)
    assert hook.grab(1, wait_s=0.1) is None


def test_a_gpu_program_on_a_hidden_desktop_is_pictured_from_inside(tmp_path):
    from je_auto_control.utils.background_desktop import _framehook, desktop
    if not _framehook.available():
        pytest.skip("the frame hook library is not built (scripts/build_frame_hook.py)")
    script = tmp_path / "gl_target.py"
    script.write_text(_GL_TARGET, encoding="utf-8")
    with desktop.BackgroundDesktop() as hidden:
        hidden.launch([sys.executable, str(script), "30"])
        window = None
        deadline = time.monotonic() + 20
        while window is None and time.monotonic() < deadline:
            window = next((w for w in hidden.windows() if w["title"] == "ac-frame-hook-test"), None)
            time.sleep(0.1)
        assert window, hidden.windows()
        time.sleep(1.0)
        picture = hidden.capture(window["window"])
        assert picture.image.size == tuple(window["rect"][2:])            # physical pixels, scaled or not
        x, y, width, height = picture.client_rect
        red, green, blue = picture.image.getpixel((x + width // 2, y + height // 2))
        assert not picture.blank
        assert abs(red - 25) <= 2
        assert abs(green - _GREEN) <= 2
        assert abs(blue - 153) <= 2


@pytest.fixture
def vk_layer(monkeypatch):
    from je_auto_control.utils.background_desktop import _vk_layer
    monkeypatch.setattr(_vk_layer, "_holders", {})
    monkeypatch.setattr(_vk_layer, "_added", {})
    return _vk_layer


def test_launched_programs_get_the_vulkan_layer_through_their_environment(vk_layer, monkeypatch):
    monkeypatch.setattr(vk_layer, "shipped", lambda: True)
    environment = vk_layer.environment_for_launch({"PATH": "p", "VK_INSTANCE_LAYERS": "VK_LAYER_other"}, True)
    assert environment["PATH"] == "p"
    assert environment["VK_ADD_LAYER_PATH"] == str(vk_layer.NATIVE)
    assert environment["VK_LOADER_LAYERS_ENABLE"] == vk_layer.LAYER_NAME
    assert environment["VK_INSTANCE_LAYERS"] == f"VK_LAYER_other{os.pathsep}{vk_layer.LAYER_NAME}"
    assert vk_layer.environment_for_launch({"PATH": "p"}, False) is None
    monkeypatch.setattr(vk_layer, "shipped", lambda: False)
    assert vk_layer.environment_for_launch({"PATH": "p"}, True) is None


def test_an_environment_block_is_sorted_and_ends_with_two_nuls(vk_layer):
    block = vk_layer.environment_block({"b": "2", "A": "1", "=C:": "hidden"})
    assert block[:] == "A=1\0b=2\0\0"


class _FakeRegistry:
    """Enough of winreg for the layer's registration: values per view under one key."""

    HKEY_LOCAL_MACHINE, KEY_QUERY_VALUE, KEY_SET_VALUE, REG_DWORD = 1, 2, 4, 5
    KEY_WOW64_64KEY, KEY_WOW64_32KEY = 0x100, 0x200

    def __init__(self, existing=()):
        self.values = {(view, name) for view, name in existing}

    class _Key:
        def __init__(self, registry, access):
            self.registry, self.view = registry, access & 0x300

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    def CreateKeyEx(self, _root, _key, _reserved, access):  # noqa: N802
        return self._Key(self, access)

    OpenKey = CreateKeyEx

    def QueryValueEx(self, key, name):  # noqa: N802
        if (key.view, name) not in self.values:
            raise FileNotFoundError(name)
        return 0, self.REG_DWORD

    def SetValueEx(self, key, name, _reserved, _kind, _value):  # noqa: N802
        self.values.add((key.view, name))

    def DeleteValue(self, key, name):  # noqa: N802
        self.values.discard((key.view, name))


def test_an_elevated_session_lists_the_layer_while_it_holds_it(vk_layer, monkeypatch):
    x64, x86 = (str(manifest) for manifest, _view in vk_layer.MANIFESTS)
    registry = _FakeRegistry(existing=[(0x200, x86)])            # someone else listed the 32-bit one already
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(vk_layer, "elevated", lambda: True)
    assert vk_layer.hold()
    assert vk_layer.hold()
    assert registry.values == {(0x100, x64), (0x200, x86)}
    vk_layer.release()
    assert (0x100, x64) in registry.values                     # one session still holds it
    vk_layer.release()
    assert registry.values == {(0x200, x86)}                    # only what this process added is gone


def test_a_session_that_is_not_elevated_registers_nothing(vk_layer, monkeypatch):
    registry = _FakeRegistry()
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(vk_layer, "elevated", lambda: False)
    assert vk_layer.hold() is False
    assert registry.values == set()


def test_the_vulkan_layers_export_what_the_loader_asks_for(vk_layer):
    import json
    if not vk_layer.shipped():
        pytest.skip("the Vulkan layer is not built (scripts/build_frame_hook.py)")
    layer = ctypes.WinDLL(str(vk_layer.ARM64_FOLDER / "ac_vk_layer_arm64.dll" if _NATIVE == "arm64"
                              else vk_layer.LAYER))
    for name in ("vkNegotiateLoaderLayerInterfaceVersion", "vkGetInstanceProcAddr", "vkGetDeviceProcAddr"):
        assert getattr(layer, name)
    arches = set()
    for manifest_path, view in vk_layer.MANIFESTS:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))["layer"]
        assert manifest["name"] == vk_layer.LAYER_NAME
        assert manifest["library_arch"] == view
        assert (vk_layer.NATIVE / manifest["library_path"]).is_file()
        arches.add(view)
    assert arches == {"64", "32"}


def test_each_library_is_built_for_its_machine(vk_layer):
    import json
    from je_auto_control.utils.background_desktop import _framehook, _inject
    expected = {_framehook.LIBRARY: 0, _framehook.LIBRARY_32: _inject.MACHINE_I386,
                _framehook.LIBRARY_ARM64: _inject.MACHINE_ARM64, vk_layer.LAYER: 0,
                _framehook.EMULATED / _framehook.LIBRARY.name: 0,
                _framehook.EMULATED / _framehook.LIBRARY_32.name: _inject.MACHINE_I386,
                vk_layer.NATIVE / "ac_vk_layer_x86.dll": _inject.MACHINE_I386,
                vk_layer.ARM64_FOLDER / "ac_vk_layer_arm64.dll": _inject.MACHINE_ARM64}
    built = {library: machine for library, machine in expected.items() if library.is_file()}
    if len(built) < len(expected):
        pytest.skip("not every library is built (scripts/build_frame_hook.py, ARM64 build tools)")
    for library, machine in built.items():
        assert _inject.image_machine(str(library)) == machine, library
    manifest = json.loads(vk_layer.ARM64_MANIFESTS[0][0].read_text(encoding="utf-8"))["layer"]
    assert manifest["library_arch"] == "64"
    assert (vk_layer.ARM64_FOLDER / manifest["library_path"]).is_file()


def test_an_arm64_program_is_given_the_arm64_layer_folder(vk_layer, monkeypatch):
    monkeypatch.setattr(vk_layer, "shipped", lambda: True)
    if not vk_layer.ARM64_MANIFESTS[0][0].is_file():
        pytest.skip("the ARM64 layer manifest is not there")
    arm64 = vk_layer.environment_for_launch({}, True, 0xAA64)
    x64 = vk_layer.environment_for_launch({}, True, 0)
    assert arm64["VK_ADD_LAYER_PATH"] == str(vk_layer.ARM64_FOLDER)
    assert x64["VK_ADD_LAYER_PATH"] == str(vk_layer.NATIVE)


def test_an_executable_says_its_machine(tmp_path):
    from je_auto_control.utils.background_desktop import _inject
    assert _inject.image_machine(sys.executable) == (_inject.MACHINE_ARM64 if _NATIVE == "arm64" else 0)
    assert _inject.image_machine(str(tmp_path / "missing.exe")) == 0
    not_pe = tmp_path / "text.exe"
    not_pe.write_bytes(b"MZ" + b"\0" * 100)
    assert _inject.image_machine(str(not_pe)) == 0


def test_load_library_is_found_in_a_kernel32_by_its_export_table():
    from je_auto_control.utils.background_desktop import _inject
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetModuleHandleW.restype = ctypes.c_void_p
    kernel32.GetProcAddress.restype = ctypes.c_void_p
    kernel32.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    base = kernel32.GetModuleHandleW("kernel32.dll")
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    image = (system / "System32" / "kernel32.dll").read_bytes()
    assert _inject.export_rva(image, "LoadLibraryW") == kernel32.GetProcAddress(base, b"LoadLibraryW") - base
    wow64 = system / "SysWOW64" / "kernel32.dll"
    if wow64.is_file():
        assert _inject.export_rva(wow64.read_bytes(), "LoadLibraryW") > 0
    assert _inject.machine_of(os.getpid()) == (_inject.MACHINE_ARM64 if _NATIVE == "arm64" else 0)


def test_an_export_is_found_in_a_programs_memory_as_in_its_own():
    from je_auto_control.utils.background_desktop import _inject
    kernel32 = _inject._kernel32()
    process = kernel32.OpenProcess(0x0410, False, os.getpid())
    try:
        for library, name in (("kernel32.dll", b"LoadLibraryW"), ("ntdll.dll", b"RtlExitUserThread")):
            base = kernel32.GetModuleHandleW(library)
            assert _inject._export_in(kernel32, process, base, name.decode()) == kernel32.GetProcAddress(base, name)
        own = _inject._Foreign(_inject._header_machine(ctypes.string_at(base, 4096)), 3, _inject._NO_LIMIT)
        assert _inject._ntdll_base(kernel32, process, own) == base
    finally:
        kernel32.CloseHandle(process)


#: What a program built for this machine is: on ARM64 Windows the ARM64 libraries are what is tested.
_NATIVE = "arm64" if platform.machine().upper() == "ARM64" else "x64"
#: Set where the GPU programs are known to run (CI's ARM64 square): there a skip would hide a failure.
_REQUIRED = "AUTOCONTROL_TEST_REQUIRE_GPU_PROGRAMS"


def _unavailable(reason: str):
    if os.environ.get(_REQUIRED) == "1":
        pytest.fail(reason)
    pytest.skip(reason)


_TARGETS = Path(__file__).resolve().parent / "gpu_targets"
_TARGET_BUILDS = {
    "gl_clear": "user32.lib gdi32.lib opengl32.lib shell32.lib",
    "d3d9_clear": "user32.lib d3d9.lib shell32.lib",
    "d3d11_clear": "user32.lib d3d11.lib dxgi.lib dxguid.lib shell32.lib",
    "d3d12_clear": "user32.lib d3d12.lib dxgi.lib dxguid.lib shell32.lib",
    "vk_clear": "user32.lib shell32.lib",
}


@pytest.fixture(scope="module")
def gpu_targets(tmp_path_factory):
    """The GPU test programs, compiled for this machine and 32-bit with MSVC; skipped where there is none."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
    try:
        import build_frame_hook as build
    finally:
        sys.path.pop(0)
    if not build.VSWHERE.exists():
        _unavailable("MSVC is not installed")
    out = tmp_path_factory.mktemp("gpu_targets")
    environment = {**os.environ, "PATH": f"{os.environ.get('PATH', '')};{build.VSWHERE.parent}"}
    for arch in (_NATIVE, "x86"):
        folder = out / arch
        folder.mkdir()
        steps = [f'call {build._vcvars(arch)} >nul']
        for name, libraries in _TARGET_BUILDS.items():
            steps.append(f'cl /nologo /O2 /W3 /I"{build.VULKAN_HEADERS}" "{_TARGETS / name}.c"'
                         f' /Fo"{folder.as_posix()}/" /Fe"{folder / name}.exe" /link {libraries} /SUBSYSTEM:WINDOWS')
        batch = folder / "build.cmd"
        batch.write_text("@echo off\r\n" + " && ".join(steps) + "\r\n", encoding="utf-8")
        result = subprocess.run(["cmd.exe", "/d", "/c", str(batch)], capture_output=True,  # nosec B603 B607
                                text=True, errors="replace", env=environment, timeout=300, check=False)
        if result.returncode != 0:
            _unavailable(f"the {arch} GPU test programs did not compile: {(result.stdout + result.stderr)[-900:]}")
    return out


_GPU_CASES = [  # label, architecture, program, arguments after the title and the seconds
    ("gl", _NATIVE, "gl_clear", []),
    ("d3d9", _NATIVE, "d3d9_clear", ["0"]),
    ("d3d9ex", _NATIVE, "d3d9_clear", ["1"]),
    ("d3d9 multisampled", _NATIVE, "d3d9_clear", ["0", "1"]),
    ("d3d11 flip Present", _NATIVE, "d3d11_clear", ["1", "0"]),
    ("d3d11 flip Present1", _NATIVE, "d3d11_clear", ["1", "1"]),
    ("d3d11 blit", _NATIVE, "d3d11_clear", ["0", "0"]),
    ("d3d11 10-bit", _NATIVE, "d3d11_clear", ["1", "0", "1"]),
    ("d3d11 hdr10", _NATIVE, "d3d11_clear", ["1", "0", "2"]),
    ("d3d11 fp16", _NATIVE, "d3d11_clear", ["1", "0", "3"]),
    ("d3d12", _NATIVE, "d3d12_clear", []),
    ("vulkan", _NATIVE, "vk_clear", []),
    ("vulkan 10-bit", _NATIVE, "vk_clear", ["1"]),
    ("vulkan hdr10", _NATIVE, "vk_clear", ["2"]),
    ("vulkan fp16", _NATIVE, "vk_clear", ["3"]),
    ("gl 32-bit", "x86", "gl_clear", []),
    ("d3d9 32-bit", "x86", "d3d9_clear", ["0"]),
    ("d3d9 multisampled 32-bit", "x86", "d3d9_clear", ["0", "1"]),
    ("d3d11 32-bit", "x86", "d3d11_clear", ["1", "0"]),
    ("d3d11 hdr10 32-bit", "x86", "d3d11_clear", ["1", "0", "2"]),
    ("d3d12 32-bit", "x86", "d3d12_clear", []),
    ("vulkan 32-bit", "x86", "vk_clear", []),
]
#: The exit codes a test program ends with when the machine cannot run it: no device or instance (2 to 5),
#: or no such format or colour space on this display (6).
_CANNOT_RUN = {2, 3, 4, 5, 6}
#: Programs that must run wherever the machine has Direct3D 9 at all: plain Direct3D 9 is given 9Ex devices
#: on a hidden desktop, where its own would be refused.
_MUST_RUN = {"d3d9", "d3d9 multisampled", "d3d9 32-bit", "d3d9 multisampled 32-bit"}


@pytest.mark.parametrize("mode", ["hidden", "offscreen"])
def test_the_portable_backend_pictures_gpu_programs(gpu_targets, mode, monkeypatch):
    """What ARM64 Windows uses, run here on x64: every case through virtual and import tables."""
    if _NATIVE == "arm64":
        pytest.skip("every program gets that backend here, so the test below is this one")
    from je_auto_control.utils.background_desktop import _framehook
    monkeypatch.setenv("AUTOCONTROL_FRAME_HOOK_DIR", str(_framehook.EMULATED))
    _picture_cases(gpu_targets, mode, _GPU_CASES)


@pytest.mark.parametrize("mode", ["hidden", "offscreen"])
def test_gpu_programs_are_pictured_from_inside(gpu_targets, mode):
    _picture_cases(gpu_targets, mode, _GPU_CASES)


def _picture_cases(gpu_targets, mode, cases):
    from je_auto_control.utils.background_desktop import _framehook, _vk_layer, desktop
    if not (_framehook.available() and _framehook.LIBRARY_32.is_file() and _vk_layer.shipped()):
        _unavailable("the frame hook libraries are not built (scripts/build_frame_hook.py)")
    with desktop.BackgroundDesktop(mode=mode) as session:
        renderers = {label: gpu_targets / f"renderer-{label.replace(' ', '-')}.txt" for label, *_rest in cases}
        pids = {label: session.launch([str(gpu_targets / arch / f"{program}.exe"), f"ac-gpu-{label}", "90", *extra,
                                       *([str(renderers[label])] if program == "gl_clear" else [])])["pid"]
                for label, arch, program, extra in cases}
        time.sleep(3.0)
        missed, ran, ran_labels = [], 0, set()
        for label, _arch, _program, _extra in cases:
            seen = _cleared_colour(session, f"ac-gpu-{label}")
            code = _exit_code(session, pids[label])
            if code in _CANNOT_RUN or (mode == "offscreen" and _software_opengl(renderers[label])):
                continue                         # this machine cannot run it (it may have shown a window first)
            assert code == _STILL_ACTIVE, f"{label} ended with {code}"
            ran += 1
            ran_labels.add(label)
            if seen is not None:
                missed.append((label, seen))
        print(f"{mode}: ran {sorted(ran_labels)}")
        assert not missed, missed
        assert ran >= len(cases) // 2, "most of the GPU test programs could not run here"
        if "d3d9ex" in ran_labels:               # the machine has Direct3D 9: plain programs must run as well
            must = {label for label, *_rest in cases} & _MUST_RUN
            assert must <= ran_labels, sorted(must - ran_labels)


_STILL_ACTIVE = 259


def _software_opengl(renderer_file):
    """Windows' own OpenGL (a machine with no GPU driver, as CI runners): it draws only the part of a window
    that is on a screen, so a parked window is black; such programs need the hidden mode."""
    return renderer_file.is_file() and "GDI Generic" in renderer_file.read_text(encoding="utf-8", errors="replace")


def _exit_code(session, pid):
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(session._processes[pid], ctypes.byref(code))
    return code.value


def _cleared_colour(session, title, tries: int = 4):
    """``None`` once the window is pictured in its program's clear colour, else what was seen last
    (an off-screen window may still be on its way out of its minimized start, and out of the list of
    visible windows for a moment)."""
    from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
    seen = None
    for _ in range(tries):
        try:
            picture = session.capture(title)
        except BackgroundDesktopError as error:
            seen = str(error)
            time.sleep(1.0)
            continue
        x, y, width, height = picture.client_rect
        centre = (x + width // 2, y + height // 2)
        if width > 0 and height > 0 and 0 <= centre[0] < picture.image.width and 0 <= centre[1] < picture.image.height:
            red, _green, blue = picture.image.getpixel(centre)
            if not picture.blank and abs(red - 25) <= 3 and abs(blue - 153) <= 3:
                return None
            seen = (picture.blank, red, blue)
        else:
            seen = ("no client area in the picture", picture.rect, picture.client_rect)
        time.sleep(1.0)
    return seen


def test_each_architecture_gets_its_own_library(framehook, monkeypatch, tmp_path):
    from je_auto_control.utils.background_desktop import _inject
    from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
    monkeypatch.delenv("AUTOCONTROL_FRAME_HOOK_DIR", raising=False)
    monkeypatch.setattr(_inject, "native_machine", lambda: 0x8664)
    assert framehook.library_for(0) == framehook.LIBRARY
    for machine, library in ((_inject.MACHINE_I386, framehook.LIBRARY_32),
                             (_inject.MACHINE_ARM64, framehook.LIBRARY_ARM64)):
        if library.is_file():
            assert framehook.library_for(machine) == library
    with pytest.raises(BackgroundDesktopError, match="machine"):
        framehook.library_for(0x1C4)                       # ARM (32-bit): none
    (tmp_path / framehook.LIBRARY.name).write_bytes(b"")
    monkeypatch.setenv("AUTOCONTROL_FRAME_HOOK_DIR", str(tmp_path))
    assert framehook.library_for(0) == tmp_path / framehook.LIBRARY.name


def test_a_program_emulated_on_arm64_windows_gets_a_library_that_rewrites_no_code(framehook, monkeypatch):
    from je_auto_control.utils.background_desktop import _inject
    monkeypatch.delenv("AUTOCONTROL_FRAME_HOOK_DIR", raising=False)
    monkeypatch.setattr(_inject, "native_machine", lambda: _inject.MACHINE_ARM64)
    assert framehook.library_for(0) == framehook.EMULATED / framehook.LIBRARY.name
    assert framehook.library_for(_inject.MACHINE_I386) == framehook.EMULATED / framehook.LIBRARY_32.name
    if framehook.LIBRARY_ARM64.is_file():
        assert framehook.library_for(_inject.MACHINE_ARM64) == framehook.LIBRARY_ARM64
    for library in (framehook.LIBRARY, framehook.LIBRARY_32):
        assert b"SuspendThread" in library.read_bytes(), "MinHook stops the other threads to rewrite code"
        assert b"SuspendThread" not in (framehook.EMULATED / library.name).read_bytes()


def test_the_machine_windows_runs_on_is_known(framehook):
    from je_auto_control.utils.background_desktop import _inject
    assert _inject.native_machine() == (_inject.MACHINE_ARM64 if _NATIVE == "arm64" else 0x8664)
