"""Chromium on a background desktop: the WebSocket client, DevTools spelling, page routing, and a live run.

The live run starts an installed Chrome or Edge on a hidden desktop, where Windows composes nothing,
and drives a page through DevTools: it types, presses Enter and reads the result from the window's
title, and its picture shows the page drawn by the browser itself.
"""
import base64
import hashlib
import os
import socket
import struct
import sys
import threading
import time

import pytest

from je_auto_control.utils.background_desktop._devtools import dom_key, read_port_file
from je_auto_control.utils.background_desktop._websocket import WebSocket
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

_WINDOWS = sys.platform == "win32"


def _frame(payload: bytes, opcode: int = 0x1) -> bytes:
    length = len(payload)
    if length < 126:
        return struct.pack("!BB", 0x80 | opcode, length) + payload
    if length < 1 << 16:
        return struct.pack("!BBH", 0x80 | opcode, 126, length) + payload
    return struct.pack("!BBQ", 0x80 | opcode, 127, length) + payload


def _read_client_frame(connection: socket.socket) -> "tuple[int, bytes]":
    def exact(count: int) -> bytes:
        data = b""
        while len(data) < count:
            data += connection.recv(count - len(data))
        return data
    first, second = exact(2)
    length = second & 0x7F
    if length == 126:
        length = struct.unpack("!H", exact(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", exact(8))[0]
    assert second & 0x80, "a client frame must be masked"
    mask = exact(4)
    return first & 0x0F, bytes(byte ^ mask[index % 4] for index, byte in enumerate(exact(length)))


def _echo_server(listener: socket.socket, seen: list) -> None:
    connection, _ = listener.accept()
    request = b""
    while b"\r\n\r\n" not in request:
        request += connection.recv(1024)
    key = next(line.split(":", 1)[1].strip() for line in request.decode().split("\r\n")
               if line.lower().startswith("sec-websocket-key"))
    seen.append(request.decode())
    accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())  # noqa: S324  # reason: the RFC 6455 handshake
    connection.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")
    _opcode, payload = _read_client_frame(connection)
    connection.sendall(_frame(b"ping!", 0x9) + _frame(payload))         # a ping first, then the echo
    seen.append(_read_client_frame(connection))                           # the client's pong
    connection.sendall(_frame(b"", 0x8))
    connection.close()


def test_the_websocket_client_round_trips_a_large_message_and_answers_a_ping():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    seen: list = []
    server = threading.Thread(target=_echo_server, args=(listener, seen), daemon=True)
    server.start()
    client = WebSocket(listener.getsockname()[1], "/devtools/browser/x", timeout=5)
    message = "x" * 70_000                                                # needs the 8-byte length
    client.send(message)
    assert client.receive() == message
    assert client.receive() is None                                       # closed
    server.join(5)
    assert "Origin" not in seen[0]
    assert seen[1] == (0xA, b"ping!")
    listener.close()


def test_only_loopback_devtools_addresses_are_accepted():
    with pytest.raises(BackgroundDesktopError):
        WebSocket(0, "/x", timeout=1)
    with pytest.raises(BackgroundDesktopError):
        WebSocket(9222, "x", timeout=1)


def test_keys_are_spelled_as_the_dom_spells_them():
    assert dom_key("enter") == ("Enter", "Enter", "\r")
    assert dom_key("a") == ("a", "KeyA", "a")
    assert dom_key("left")[:2] == ("ArrowLeft", "ArrowLeft")
    with pytest.raises(BackgroundDesktopError):
        dom_key("no-such-key")


def test_the_port_file_is_read_once_written(tmp_path):
    (tmp_path / "DevToolsActivePort").write_text("43210\n/devtools/browser/abc\n", encoding="utf-8")
    assert read_port_file(str(tmp_path)) == (43210, "/devtools/browser/abc")
    with pytest.raises(BackgroundDesktopError):
        read_port_file(str(tmp_path / "missing"), wait_s=0.2)


@pytest.mark.skipif(not _WINDOWS, reason="Chromium windows are Windows windows here")
def test_a_window_finds_its_page_and_a_point_its_css_pixels():
    from je_auto_control.utils.background_desktop._chromium import Route, _matching_page
    pages = [{"title": "Inbox", "targetId": "1"}, {"title": "Inbox (3)", "targetId": "2"}]
    assert _matching_page(pages, "Inbox (3) - Microsoft Edge")["targetId"] == "2"
    assert _matching_page([{"title": "", "targetId": "9"}], "New tab")["targetId"] == "9"
    assert _matching_page(pages, "Something else") is None
    route = Route(devtools=None, session="s", content=(100, 200, 500, 600), ratio=2.0)
    assert route.page_point(150, 260) == (25.0, 30.0)
    assert route.page_point(50, 260) is None                                # on the browser's toolbar


def _installed_chromium() -> str:
    for path in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                 r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                 r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                 r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(path):
            return path
    return ""


_PAGE = """<!doctype html><title>ac-cdp-test</title><input id="t" style="width: 300px">
<script>
t.addEventListener('keydown', e => { if (e.key === 'Enter') document.title = 'enter: ' + t.value; });
</script>"""


def _real_profile_folder() -> str:
    """The user's profile folder as Windows knows it (the suite points ``USERPROFILE`` at a scratch one)."""
    import ctypes
    from ctypes import wintypes
    folder_id = (ctypes.c_byte * 16)()
    ctypes.WinDLL("ole32").CLSIDFromString("{5E6C858F-0E22-4760-9AFE-EA3317B67173}", ctypes.byref(folder_id))
    path = ctypes.c_wchar_p()
    shell32 = ctypes.WinDLL("shell32")
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE,
                                             ctypes.POINTER(ctypes.c_wchar_p)]
    if shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(path)) != 0:
        return ""
    value = path.value or ""
    ctypes.WinDLL("ole32").CoTaskMemFree(path)
    return value


def _poll(read, seconds: float = 20.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = read()
        if value:
            return value
        time.sleep(0.1)
    return read()


@pytest.mark.skipif(not _WINDOWS or not _installed_chromium(), reason="needs Chrome or Edge on Windows")
def test_a_browser_on_a_hidden_desktop_is_driven_and_seen_through_devtools(tmp_path, monkeypatch):
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    pytest.importorskip("comtypes", reason="the page's field is found through UI Automation ([accessibility])")
    # Chrome started with a scratch USERPROFILE (as the suite sets it) exits without opening DevTools.
    monkeypatch.setenv("USERPROFILE", _real_profile_folder() or os.environ["USERPROFILE"])
    page = tmp_path / "page.html"
    page.write_text(_PAGE, encoding="utf-8")
    with BackgroundDesktop() as hidden:
        hidden.launch([_installed_chromium(), "--no-first-run", "--no-default-browser-check", page.as_uri()],
                      chromium=True)
        window = _poll(lambda: next((w for w in hidden.windows() if w["title"].startswith("ac-cdp-test")),
                                    None))
        assert window, hidden.windows()
        def edits() -> list:                       # the address bar is one; wait for the page's to be read too
            found = [c for c in hidden.controls(window["window"], max_depth=30, max_nodes=2000)
                     if c["role"] == "edit" and c["rect"][2] >= 200]
            return found if len(found) >= 2 else []

        field = max(_poll(edits), key=lambda control: control["rect"][1])     # below the address bar
        assert hidden.click(window["window"], *field["center"])["via"] == "devtools"   # a page loaded in the
        assert hidden.type_text(window["window"], "typed")["via"] == "devtools"      # background focuses nothing
        assert hidden.press_key(window["window"], "enter")["via"] == "devtools"
        assert _poll(lambda: any(w["title"].startswith("enter: typed") for w in hidden.windows()))
        assert not hidden.capture(window["window"]).blank
