"""Cancel a tool call whose HTTP client went away.

MCP 2026-07-28 has no session to send ``notifications/cancelled`` into: a
client cancels a request by closing its response stream. Nothing looked at
the connection while a tool ran, so the call went on to its end -- moving the
mouse, typing -- for a client that had given up on it. Earlier revisions say
a disconnect is not a cancellation, and are left alone.
"""
import selectors
import socket
import ssl
import threading
from contextlib import contextmanager
from typing import Callable, Iterator

from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: Seconds between two looks at the connection.
_POLL_S = 0.25
_PEEK_BYTES = 4096
#: TLS records: their header's length, and the content types used below.
_TLS_HEADER, _TLS_ALERT, _TLS_DATA = 5, 21, 23
#: An encrypted TLS 1.3 alert: two bytes, its real type and a 16-byte tag.
_TLS13_ALERT_SIZE = 19


def _ends_tls(received: bytes) -> bool:
    """Whether unread TLS records hold an alert: the peer's goodbye, or its failure.

    The records are only looked at. Decrypting them would take the ``SSL``
    object from the thread that is writing the response.
    """
    offset = 0
    while offset + _TLS_HEADER <= len(received):
        kind = received[offset]
        size = int.from_bytes(received[offset + 3:offset + _TLS_HEADER], "big")
        if kind == _TLS_ALERT or (kind == _TLS_DATA and size == _TLS13_ALERT_SIZE):
            return True
        offset += _TLS_HEADER + size
    return False


def client_left(connection: socket.socket) -> bool:
    """Whether the peer closed ``connection``; never waits, never consumes what it sent."""
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(connection, selectors.EVENT_READ)
            if not selector.select(0):
                return False
        # The plain socket's own recv: an SSLSocket refuses flags.
        received = socket.socket.recv(connection, _PEEK_BYTES, socket.MSG_PEEK)
    except (BlockingIOError, InterruptedError, TimeoutError):
        return False
    except (OSError, ValueError):       # ValueError: closed here meanwhile
        return True
    return not received or (isinstance(connection, ssl.SSLSocket) and _ends_tls(received))


@contextmanager
def cancel_on_disconnect(connection: socket.socket, cancel: Callable[[], bool]) -> Iterator[None]:
    """Call ``cancel`` when the peer of ``connection`` leaves while the block runs.

    ``cancel`` answers whether it found the call; it is repeated until it
    does, because the client may leave before the call has been registered.
    """
    done = threading.Event()

    def watch() -> None:
        while not done.wait(_POLL_S):
            if client_left(connection) and cancel():
                autocontrol_logger.info("MCP client closed the connection; its call is cancelled")
                return

    watcher = threading.Thread(target=watch, daemon=True, name="MCPDisconnectWatch")
    watcher.start()
    try:
        yield
    finally:
        done.set()
        watcher.join()      # the socket is closed, and its number reused, after this


__all__ = ["cancel_on_disconnect", "client_left"]
