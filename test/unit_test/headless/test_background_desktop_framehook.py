"""Frames read from inside a program the background desktop launched (Windows only)."""
import ctypes
import os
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


def test_a_served_frame_is_read_upright_and_pasted_over_the_client_area(framehook, monkeypatch):
    view = ctypes.create_string_buffer(framehook.HEADER_BYTES + 4 * 4 * 3)
    hook = object.__new__(framehook.FrameHook)
    hook._view = ctypes.addressof(view)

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
    assert not filled.blank and filled.image.size == (40, 30)
    assert filled.image.getpixel((0, 0)) == (255, 255, 255)              # the frame outside the client area
    assert filled.image.getpixel((20, 5)) == (0, 0, 255)                 # the frame's top row, scaled in


def test_a_frame_that_never_comes_is_none(framehook):
    view = ctypes.create_string_buffer(framehook.HEADER_BYTES + 16)
    hook = object.__new__(framehook.FrameHook)
    hook._view = ctypes.addressof(view)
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
        assert abs(red - 25) <= 2 and abs(green - _GREEN) <= 2 and abs(blue - 153) <= 2


def test_launched_programs_get_the_vulkan_layer_through_their_environment(framehook, monkeypatch):
    monkeypatch.setattr(framehook, "available", lambda: True)
    monkeypatch.delenv("AUTOCONTROL_NO_FRAME_HOOK", raising=False)
    if not framehook.LAYER.is_file():
        pytest.skip("the Vulkan layer is not built (scripts/build_frame_hook.py)")
    environment = framehook.launch_environment({"PATH": "p", "VK_INSTANCE_LAYERS": "VK_LAYER_other"})
    assert environment["PATH"] == "p"
    assert environment["VK_ADD_LAYER_PATH"] == str(framehook.NATIVE)
    assert environment["VK_LOADER_LAYERS_ENABLE"] == framehook.LAYER_NAME
    assert environment["VK_INSTANCE_LAYERS"] == f"VK_LAYER_other{os.pathsep}{framehook.LAYER_NAME}"
    monkeypatch.setenv("AUTOCONTROL_NO_FRAME_HOOK", "1")
    assert framehook.launch_environment({"PATH": "p"}) is None


def test_an_environment_block_is_sorted_and_ends_with_two_nuls(framehook):
    block = framehook.environment_block({"b": "2", "A": "1", "=C:": "hidden"})
    assert block[:] == "A=1\0b=2\0\0"


def test_the_vulkan_layer_exports_what_the_loader_asks_for(framehook):
    import json
    if not framehook.LAYER.is_file():
        pytest.skip("the Vulkan layer is not built (scripts/build_frame_hook.py)")
    layer = ctypes.WinDLL(str(framehook.LAYER))
    for name in ("vkNegotiateLoaderLayerInterfaceVersion", "vkGetInstanceProcAddr", "vkGetDeviceProcAddr"):
        assert getattr(layer, name)
    manifest = json.loads(framehook.LAYER_MANIFEST.read_text(encoding="utf-8"))["layer"]
    assert manifest["name"] == framehook.LAYER_NAME
    assert (framehook.NATIVE / manifest["library_path"]).resolve() == framehook.LAYER.resolve()


_TARGETS = Path(__file__).resolve().parent / "gpu_targets"
_TARGET_BUILDS = {
    "d3d11_clear": "user32.lib d3d11.lib dxgi.lib dxguid.lib shell32.lib",
    "d3d12_clear": "user32.lib d3d12.lib dxgi.lib dxguid.lib shell32.lib",
    "vk_clear": "user32.lib shell32.lib",
}


@pytest.fixture(scope="module")
def gpu_targets(tmp_path_factory):
    """The GPU test programs, compiled with MSVC; skipped where there is none."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
    try:
        import build_frame_hook as build
    finally:
        sys.path.pop(0)
    if not build.VSWHERE.exists():
        pytest.skip("MSVC is not installed")
    out = tmp_path_factory.mktemp("gpu_targets")
    steps = [f'call "{build._vcvars()}" >nul']
    for name, libraries in _TARGET_BUILDS.items():
        steps.append(f'cl /nologo /O2 /W3 /I"{build.VULKAN_HEADERS}" "{_TARGETS / name}.c" /Fo"{out.as_posix()}/"'
                     f' /Fe"{out / name}.exe" /link {libraries} /SUBSYSTEM:WINDOWS')
    batch = out / "build.cmd"
    batch.write_text("@echo off\r\n" + " && ".join(steps) + "\r\n", encoding="utf-8")
    environment = {**os.environ, "PATH": f"{os.environ.get('PATH', '')};{build.VSWHERE.parent}"}
    result = subprocess.run(["cmd.exe", "/d", "/c", str(batch)], capture_output=True, text=True,  # nosec B603 B607
                            errors="replace", env=environment, timeout=300, check=False)
    if result.returncode != 0:
        pytest.skip(f"the GPU test programs did not compile: {result.stdout[-300:]}")
    return out


_GPU_CASES = [
    ("d3d11 flip Present", "d3d11_clear", ["1", "0"]),
    ("d3d11 flip Present1", "d3d11_clear", ["1", "1"]),
    ("d3d11 blit", "d3d11_clear", ["0", "0"]),
    ("d3d12", "d3d12_clear", []),
    ("vulkan", "vk_clear", []),
]
#: The exit codes a test program ends with when the machine has no such API (no device, no instance).
_NO_API = {2, 3, 4, 5}


@pytest.mark.parametrize("mode", ["hidden", "offscreen"])
def test_direct3d_and_vulkan_programs_are_pictured_from_inside(gpu_targets, mode):
    from je_auto_control.utils.background_desktop import _framehook, desktop
    if not (_framehook.available() and _framehook.LAYER.is_file()):
        pytest.skip("the frame hook libraries are not built (scripts/build_frame_hook.py)")
    with desktop.BackgroundDesktop(mode=mode) as session:
        pids = {label: session.launch([str(gpu_targets / f"{program}.exe"), f"ac-gpu-{label}", "40", *extra])["pid"]
                for label, program, extra in _GPU_CASES}
        found, deadline = {}, time.monotonic() + 20
        while len(found) < len(_GPU_CASES) and time.monotonic() < deadline:
            found = {w["title"]: w for w in session.windows() if w["title"].startswith("ac-gpu-")}
            time.sleep(0.2)
        time.sleep(1.0)
        missed = []
        for label, _program, _extra in _GPU_CASES:
            window = found.get(f"ac-gpu-{label}")
            if window is None:
                code = ctypes.c_ulong()
                ctypes.windll.kernel32.GetExitCodeProcess(session._processes[pids[label]], ctypes.byref(code))
                assert code.value in _NO_API, f"{label} ended with {code.value} and showed no window"
                continue                                     # this machine has no such API
            seen = _cleared_colour(session, window["window"])
            if seen is not None:
                missed.append((label, seen))
        assert not missed, missed


def _cleared_colour(session, window, tries: int = 4):
    """``None`` once the window is pictured in its program's clear colour, else what was seen last
    (an off-screen window may still be on its way out of its minimized start)."""
    seen = None
    for _ in range(tries):
        picture = session.capture(window)
        x, y, width, height = picture.client_rect
        centre = (x + width // 2, y + height // 2)
        if width > 0 and height > 0 and 0 <= centre[0] < picture.image.width and 0 <= centre[1] < picture.image.height:
            red, _green, blue = picture.image.getpixel(centre)
            if not picture.blank and abs(red - 25) <= 2 and abs(blue - 153) <= 2:
                return None
            seen = (picture.blank, red, blue)
        else:
            seen = ("no client area in the picture", picture.rect, picture.client_rect)
        time.sleep(1.0)
    return seen
