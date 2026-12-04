"""The smallest WebSocket client the DevTools connection needs: text frames over a loopback socket.

RFC 6455 from the standard library alone, so a Chromium browser launched on a background desktop can be
driven without a new dependency. Only ``127.0.0.1`` is ever connected to, no ``Origin`` header is sent
(Chromium refuses web origins it was not told to allow), and frames larger than :data:`MAX_FRAME` are
refused rather than read into memory.
"""
import base64
import hashlib
import os
import socket
import struct
from typing import Optional

from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_TEXT, _CLOSE, _PING, _PONG, _CONTINUATION = 0x1, 0x8, 0x9, 0xA, 0x0
#: The largest message accepted (a full-page screenshot of a large window fits easily).
MAX_FRAME = 64 * 1024 * 1024
_HEADER_LIMIT = 16 * 1024


class WebSocket:
    """A client connection to ``ws://127.0.0.1:<port><path>`` exchanging text messages."""

    def __init__(self, port: int, path: str, timeout: float) -> None:
        """Connect and complete the opening handshake."""
        if not 0 < int(port) < 65536 or not path.startswith("/"):
            raise BackgroundDesktopError(f"not a DevTools address: port {port}, path {path!r}")
        self._socket = socket.create_connection(("127.0.0.1", int(port)), timeout=timeout)
        try:
            self._handshake(int(port), path)
        except BaseException:
            self._socket.close()
            raise

    def _handshake(self, port: int, path: str) -> None:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                   f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self._socket.sendall(request.encode("ascii"))
        header = b""
        while b"\r\n\r\n" not in header:
            chunk = self._socket.recv(1024)
            if not chunk or len(header) > _HEADER_LIMIT:
                raise BackgroundDesktopError("the DevTools socket closed during its handshake")
            header += chunk
        head, _, self._pending = header.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        # RFC 6455 fixes SHA-1 for the handshake's accept value; it guards nothing here.
        digest = hashlib.sha1((key + _GUID).encode("ascii"), usedforsecurity=False).digest()
        expected = base64.b64encode(digest).decode("ascii")
        accepted = any(line.lower().startswith("sec-websocket-accept:")
                       and line.split(":", 1)[1].strip() == expected for line in lines[1:])
        if not lines[0].startswith("HTTP/1.1 101") or not accepted:
            raise BackgroundDesktopError(f"DevTools refused the connection: {lines[0]!r}")

    def _read_exact(self, count: int) -> bytes:
        data = self._pending[:count]
        self._pending = self._pending[count:]
        while len(data) < count:
            chunk = self._socket.recv(min(count - len(data), 1 << 20))
            if not chunk:
                raise BackgroundDesktopError("the DevTools socket closed")
            data += chunk
        return data

    def send(self, text: str) -> None:
        """Send one text message (masked, as a client must)."""
        payload = text.encode("utf-8")
        length = len(payload)
        if length < 126:
            header = struct.pack("!BB", 0x80 | _TEXT, 0x80 | length)
        elif length < 1 << 16:
            header = struct.pack("!BBH", 0x80 | _TEXT, 0x80 | 126, length)
        else:
            header = struct.pack("!BBQ", 0x80 | _TEXT, 0x80 | 127, length)
        mask = os.urandom(4)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self._socket.sendall(header + mask + masked)

    def _frame(self) -> "tuple[bool, int, bytes]":
        first, second = self._read_exact(2)
        length = second & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._read_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._read_exact(8))[0]
        if length > MAX_FRAME:
            raise BackgroundDesktopError(f"a DevTools message of {length} bytes is larger than allowed")
        mask = self._read_exact(4) if second & 0x80 else b""
        payload = self._read_exact(length)
        if mask:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        return bool(first & 0x80), first & 0x0F, payload

    def receive(self) -> Optional[str]:
        """The next text message; ``None`` once the other side closed. Answers pings on the way."""
        parts = []
        while True:
            final, opcode, payload = self._frame()
            if opcode == _CLOSE:
                return None
            if opcode == _PING:
                self._control(_PONG, payload)
                continue
            if opcode in (_TEXT, _CONTINUATION):
                parts.append(payload)
                if sum(len(part) for part in parts) > MAX_FRAME:
                    raise BackgroundDesktopError("a DevTools message is larger than allowed")
                if final:
                    return b"".join(parts).decode("utf-8")

    def _control(self, opcode: int, payload: bytes) -> None:
        mask = os.urandom(4)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload[:125]))
        self._socket.sendall(struct.pack("!BB", 0x80 | opcode, 0x80 | len(masked)) + mask + masked)

    def settimeout(self, timeout: float) -> None:
        """How long a send or receive may wait."""
        self._socket.settimeout(timeout)

    def close(self) -> None:
        """Say goodbye and close the socket."""
        try:
            self._control(_CLOSE, b"")
        except OSError:
            pass                                        # the browser is already gone
        self._socket.close()
