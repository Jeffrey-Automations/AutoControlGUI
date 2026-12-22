"""Bound a socket's blocking writes, over TLS as well, without touching its receive side.

``SO_SNDTIMEO`` does that alone for a plain socket, and for TLS on Windows. On
Linux and macOS it does nothing for TLS: the write that timed out reports
``EAGAIN``, and Python's ``ssl`` answers that on a blocking socket by writing
again, for as long as the peer does not read. There a watchdog thread ends the
connection instead, which is the one thing that gets the write out.
"""
import socket
import ssl
import threading
import time
from typing import Optional

from je_auto_control.utils.logging.logging_instance import autocontrol_logger
from je_auto_control.utils.remote_desktop.input_send_queue import set_send_timeout

#: One TLS record. The limit is on each of these, not on the whole message:
#: a large message on a slow line is progress, not a stall. Windows times a
#: whole ``sendall`` on a plain socket as well.
_SLICE_BYTES = 16 * 1024
_CHECKS_PER_LIMIT = 4
#: How much of the limit a failed write must have waited to have failed by it: Windows' timer ticks coarsely.
_LIMIT_REACHED = 0.9


class BoundedWriter:
    """``sendall`` that ends the connection when the peer takes nothing for ``seconds``.

    A write that fails has left part of a message on the wire, so whatever
    followed it would be read as the middle of that message: any failure shuts
    the socket down. Calls must not overlap (the channels hold their send lock).
    """

    def __init__(self, sock: socket.socket, seconds: float) -> None:
        self._sock = sock
        self._seconds = float(seconds)
        self._started: Optional[float] = None
        self._expired = False
        self._stopped = threading.Event()
        set_send_timeout(sock, self._seconds)
        self._watched = isinstance(sock, ssl.SSLSocket)
        if self._watched:
            threading.Thread(target=self._watch, name="rd-send-watchdog", daemon=True).start()

    def sendall(self, data: bytes) -> None:
        """Write all of ``data``, or raise :class:`OSError` with the connection shut down."""
        try:
            self._send_slices(memoryview(data))
        except OSError as error:
            self._shut_down()
            if self._expired or isinstance(error, BlockingIOError):   # what SO_SNDTIMEO raises on POSIX
                raise TimeoutError(
                    f"the peer took no data for {self._seconds:g} s; connection closed") from error
            raise

    def stop(self) -> None:
        """End the watchdog; the socket stays as it is."""
        self._stopped.set()

    def _send_slices(self, data: memoryview) -> None:
        try:
            for start in range(0, len(data), _SLICE_BYTES):
                self._started = began = time.monotonic()
                self._sock.sendall(data[start:start + _SLICE_BYTES])
        except OSError:
            # Windows ends the write itself, and Python 3.11's ssl reports that as an unexpected EOF.
            if time.monotonic() - began >= self._seconds * _LIMIT_REACHED:
                self._expired = True
            raise
        finally:
            self._started = None

    def _watch(self) -> None:
        while not self._stopped.wait(self._seconds / _CHECKS_PER_LIMIT):
            if self._sock.fileno() < 0:
                return
            started = self._started
            if started is not None and time.monotonic() - started > self._seconds:
                self._expired = True
                self._shut_down()
                return

    def _shut_down(self) -> None:
        try:
            # Not SSLSocket.shutdown(): it drops the TLS object first, and a
            # write that got through just then would go on in plain text.
            socket.socket.shutdown(self._sock, socket.SHUT_RDWR)
        except OSError as error:
            autocontrol_logger.debug("remote_desktop: shutdown after a failed write: %r", error)


__all__ = ["BoundedWriter"]
