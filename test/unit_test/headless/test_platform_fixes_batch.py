"""Headless regressions for platform backend fixes and continuous desktop noninterference."""
from __future__ import annotations

import base64
import importlib.util
import io
import pathlib
import sys
import threading
import types
from unittest.mock import patch

import numpy as np
from PIL import Image
import pytest

import je_auto_control
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.hotkey import backends as hotkey_backends
from je_auto_control.utils.hotkey.backends.base import HotkeyBackend
from je_auto_control.utils.hotkey.backends.linux_backend import LinuxHotkeyBackend
from je_auto_control.utils.hotkey.hotkey_daemon import BackendContext, HotkeyBinding, HotkeyDaemon
from je_auto_control.utils.process_memory.background_ops import (
    DesktopNoninterferenceMonitor, DesktopSample,
)
from headless import _xlib_stub


def test_continuous_noninterference_watcher_catches_mid_operation_spike():
    base = DesktopSample(100, 500, 400, 300, 10)
    spike = DesktopSample(100, 500, 450, 300, 10)
    samples = iter([base, spike, base, base, base])

    returned = threading.Event()

    def probe():
        reading = next(samples, None)
        if reading is None:  # the cursor is back and the thread has seen all of it
            returned.set()
        return reading or base

    monitor = DesktopNoninterferenceMonitor(probe=probe)
    with monitor.watch(interval_s=0.002) as watcher:
        assert returned.wait(timeout=10.0)
    assert watcher.evidence.status == "user_active"
    assert watcher.evidence.detail == "cursor_moved"
    assert watcher.evidence.samples >= 3


def test_win_clipboard_get_bounds_by_globalsize_without_nul(monkeypatch):
    from je_auto_control.utils.clipboard import clipboard, win32_clipboard_api

    payload = "hello".encode("utf-16-le")  # intentionally no NUL terminator
    monkeypatch.setattr(win32_clipboard_api, "get_clipboard_format", lambda fmt: payload if fmt == 13 else None)
    assert clipboard._win_get() == "hello"

    payload_with_nul = "first\x00trailing".encode("utf-16-le")
    monkeypatch.setattr(win32_clipboard_api, "get_clipboard_format", lambda fmt: payload_with_nul)
    assert clipboard._win_get() == "first"


def test_x11_decode_pixel_supports_16bit_rgb565_15bit_rgb555_and_rejects_short(monkeypatch):
    screen_path = (pathlib.Path(je_auto_control.__file__).parent
                   / "linux_with_x11" / "screen" / "x11_linux_screen.py")
    _xlib_stub.install(monkeypatch)
    monkeypatch.setattr("je_auto_control.utils.platform_id.is_x11_unix", lambda: True)
    spec = importlib.util.spec_from_file_location("_x11_screen_under_test", screen_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert mod._decode_pixel(bytes([10, 20, 30, 0])) == (30, 20, 10)
    # 16-bit RGB565 pure red (0xF800), pure green (0x07E0), pure blue (0x001F)
    assert mod._decode_pixel((0xF800).to_bytes(2, "little"), depth=16) == (255, 0, 0)
    assert mod._decode_pixel((0x07E0).to_bytes(2, "little"), depth=16) == (0, 255, 0)
    assert mod._decode_pixel((0x001F).to_bytes(2, "little"), depth=16) == (0, 0, 255)
    # 15-bit RGB555 pure red (0x7C00)
    assert mod._decode_pixel((0x7C00).to_bytes(2, "little"), depth=15) == (255, 0, 0)
    # What a real server sends for one pixel: the scanline padded to 32 bits.
    assert mod._decode_pixel((0xF800).to_bytes(4, "little"), depth=16) == (255, 0, 0)
    assert mod._decode_pixel((0x7C00).to_bytes(4, "little"), depth=15) == (255, 0, 0)
    with pytest.raises(AutoControlException):
        mod._decode_pixel(b"\x01")


@pytest.mark.skipif(sys.platform != "win32", reason="Interception is Windows-only")
def test_interception_pause_sends_e1_1d_45_not_right_ctrl():
    from je_auto_control.windows.interception import _dll

    assert _dll.vk_to_strokes(0x13) == ((0x1D, _dll.KEY_E1), (0x45, 0))
    assert _dll.vk_to_scancode(0x13)[1] is False


def test_libei_region_point_prefers_shifted_primary_on_negative_origin(monkeypatch):
    from je_auto_control.linux_wayland import libei

    backend = libei.LibeiBackend.__new__(libei.LibeiBackend)
    # Left monitor at (-1920, 0), primary at (0, 0) -> EIS regions start at (0, 0) and (1920, 0)
    monkeypatch.setattr(backend, "_device_regions", lambda _dev: [(0, 0, 1920, 1080), (1920, 0, 1920, 1080)])
    monkeypatch.setattr(libei, "layout_origin", lambda: (-1920, 0))
    assert backend._region_point(1, 100, 100) == (2020.0, 100.0)
    assert backend._region_point(1, -1820, 100) == (100.0, 100.0)


def test_x11_hotkey_async_bad_access_refuses_registration_and_rolls_back(monkeypatch):
    fake = _xlib_stub.install(monkeypatch)
    fake.keycodes = {_xlib_stub.KEYSYMS["k"]: 45}
    ctrl = _xlib_stub.X_CONSTANTS["ControlMask"]
    caps = _xlib_stub.X_CONSTANTS["LockMask"]
    fake.root.grab_async_errors[(45, ctrl | caps)] = RuntimeError("BadAccess")

    backend = LinuxHotkeyBackend()
    backend._sync(fake, fake.root, [HotkeyBinding("b1", "ctrl+k", "script.json")])
    assert backend._registered == {}
    assert fake.root.grabbed == []


def test_hotkey_daemon_dispatches_scripts_off_listener_thread(monkeypatch):
    listener_thread = []
    worker_thread = []
    done = threading.Event()

    class _Backend(HotkeyBackend):
        name = "test-bg"

        def run_forever(self, context: BackendContext) -> None:
            listener_thread.append(threading.current_thread().name)
            context.fire("b1")
            done.wait(timeout=2.0)
            context.stop_event.set()

    monkeypatch.setattr(hotkey_backends, "get_backend", lambda: _Backend())
    from je_auto_control.utils.hotkey import hotkey_daemon as mod
    monkeypatch.setattr(mod, "read_executable_action_json", lambda _path: [["AC_noop"]])

    def run_actions(_actions):
        worker_thread.append(threading.current_thread().name)
        done.set()

    daemon = HotkeyDaemon(executor=run_actions)
    daemon.bind("ctrl+k", "script.json", binding_id="b1")
    daemon.start()
    try:
        assert done.wait(timeout=3.0)
    finally:
        daemon.stop(timeout=2.0)
    assert listener_thread and worker_thread
    assert worker_thread[0] != listener_thread[0]
    assert worker_thread[0].startswith("AutoControlHotkeyWorker")


def test_macos_list_windows_sets_ax_messaging_timeout(monkeypatch):
    from je_auto_control.wrapper.window_backends.macos_backend import MacOSWindowBackend

    timeouts = []
    ax = types.ModuleType("ApplicationServices")
    ax.AXUIElementCreateApplication = lambda pid: ("app", pid)
    ax.AXUIElementSetMessagingTimeout = lambda elem, sec: timeouts.append((elem, sec))
    ax.AXUIElementCopyAttributeValue = lambda elem, attr, _unused: (0, [])
    monkeypatch.setitem(sys.modules, "ApplicationServices", ax)

    backend = MacOSWindowBackend.__new__(MacOSWindowBackend)
    assert backend._ax_windows_for(42) == []
    assert timeouts == [(("app", 42), 0.25)]


def test_openai_vlm_downscales_large_png_and_unscales_returned_coords():
    from je_auto_control.utils.vision.backends.openai_backend import OpenAIVLMBackend

    img = Image.new("RGB", (1920, 1080), (10, 20, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    raw_png = buf.getvalue()

    captured_urls = []

    class _FakeCompletions:
        def create(self, **kwargs):
            content = kwargs["messages"][0]["content"]
            captured_urls.append(content[1]["image_url"]["url"])
            return types.SimpleNamespace(
                choices=[types.SimpleNamespace(message=types.SimpleNamespace(content='{"x": 683, "y": 384}'))],
                usage=None,
            )

    backend = OpenAIVLMBackend.__new__(OpenAIVLMBackend)
    backend.available = True
    backend.last_usage = None
    backend._client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=_FakeCompletions()))

    coords = backend.locate(raw_png, "center button")
    assert coords is not None
    # Sent image was fitted to 1365x768; (683, 384) maps back near (960, 540)
    sent_b64 = captured_urls[0].split(",", 1)[1]
    with Image.open(io.BytesIO(base64.b64decode(sent_b64))) as sent_img:
        assert sent_img.size == (1365, 768)
    assert abs(coords[0] - 960) <= 2 and abs(coords[1] - 540) <= 2


def test_paddleocr_v3_kwargs_and_dict_result_supported():
    from je_auto_control.utils.ocr.backends import paddleocr_backend

    paddleocr_backend._paddle = None
    paddleocr_backend._readers.clear()

    class _PaddleV3:
        def __init__(self, *, use_textline_orientation=False, lang="en"):
            self.lang = lang
            self.orient = use_textline_orientation

        def ocr(self, _frame):
            return [{
                "rec_texts": ["你好", "低分"],
                "rec_scores": [0.95, 0.2],
                "rec_polys": [
                    [(10, 20), (90, 20), (90, 50), (10, 50)],
                    [(0, 0), (10, 0), (10, 10), (0, 10)],
                ],
            }]

    try:
        with patch.object(paddleocr_backend, "_load", return_value=_PaddleV3):
            backend = paddleocr_backend.PaddleOCRBackend()
            matches = backend.image_to_matches(np.zeros((100, 100, 3), dtype=np.uint8), "zh-TW", 50.0)
        assert len(matches) == 1
        assert matches[0].text == "你好"
        assert (matches[0].x, matches[0].y, matches[0].width, matches[0].height) == (10, 20, 80, 30)
    finally:
        paddleocr_backend._paddle = None
        paddleocr_backend._readers.clear()
