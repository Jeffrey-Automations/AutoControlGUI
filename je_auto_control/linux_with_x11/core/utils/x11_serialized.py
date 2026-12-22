"""Let several threads share one python-xlib connection."""
import threading
from typing import Any, Callable, Optional


def open_shared(open_display: Callable[..., Any], name: Optional[str] = None) -> Any:
    """Open a connection that several threads may use at once.

    python-xlib gives a connection locks that do nothing unless
    ``Xlib.threaded`` was imported before it was opened.
    """
    import Xlib.threaded  # noqa: F401  # reason: imported for its effect on every connection opened from here on
    return serialized(open_display(name) if name else open_display())


def serialized(display: Any) -> Any:
    """Make ``display`` safe to use from several threads; returns it.

    python-xlib 0.33 loses a wake-up when two threads wait for replies: one
    reads the other's reply off the socket after that thread last looked for it,
    and the other then waits for good. A script moving the pointer while
    another thread read its position hung within seconds. Here one thread at a
    time does the reading, and looks again for its reply once it is its turn.

    Do not wait for events on such a connection: ``next_event`` is left as it
    is, and holds the socket until one comes.
    """
    protocol = getattr(display, "display", None)
    original = getattr(protocol, "send_and_recv", None)
    if protocol is None or original is None or getattr(protocol, "serialized_by_autocontrol", False):
        return display
    turn = threading.Lock()

    def send_and_recv(flush: bool = False, event: bool = False, request: Any = None, recv: bool = False) -> None:
        # The caller holds send_recv_lock, which the original releases.
        if event:
            original(event=True)
            return
        protocol.send_recv_lock.release()
        with turn:
            protocol.send_recv_lock.acquire()
            if protocol.socket_error:
                protocol.send_recv_lock.release()
                raise protocol.socket_error
            if request is not None and not _unanswered(protocol, request):
                protocol.send_recv_lock.release()
                return
            original(flush=flush, request=request, recv=recv)

    protocol.send_and_recv = send_and_recv
    protocol.serialized_by_autocontrol = True
    return display


def _unanswered(protocol: Any, serial: Any) -> bool:
    """Whether the request numbered ``serial`` still waits to be sent or answered."""
    with protocol.request_queue_lock:
        queued = any(request._serial == serial for request, _wait in protocol.request_queue)
    return queued or any(request._serial == serial for request in protocol.sent_requests)


__all__ = ["open_shared", "serialized"]
