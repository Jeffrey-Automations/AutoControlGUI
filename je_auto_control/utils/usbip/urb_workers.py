"""Run one USB/IP client's URBs, each endpoint on a thread of its own.

A read from a device that has nothing to say waits, and a keyboard or a mouse
always has one waiting. Served one URB at a time, a control request behind it
waited for seconds, and the read could not be cancelled.
"""
from __future__ import annotations

import queue
import socket
import threading
from typing import Any, Dict, List, Optional, Tuple

from je_auto_control.utils.logging.logging_instance import autocontrol_logger
from je_auto_control.utils.usbip.backend import UrbBackend, UrbRequest, UrbResponse
from je_auto_control.utils.usbip.protocol import encode_ret_submit, encode_ret_unlink

_ECONNRESET = -104  # how the kernel reports an URB that was unlinked in time
_ETIMEDOUT = -110
_EPROTO = -71
#: URBs one client may have waiting; more ends the connection.
_MAX_PENDING = 4096


class UrbWorkers:
    """Submits URBs for one connection and writes each reply when it is there."""

    def __init__(self, sock: socket.socket, backend: UrbBackend) -> None:
        self._sock = sock
        self._backend = backend
        self._send_lock = threading.Lock()
        self._lock = threading.Lock()
        self._pending: Dict[int, Any] = {}      # by seqnum; one that is gone was unlinked
        self._queues: Dict[Tuple[int, int], "queue.SimpleQueue[Any]"] = {}
        self._threads: List[threading.Thread] = []
        self._closed = threading.Event()

    def send(self, reply: bytes) -> None:
        """Write one whole reply."""
        with self._send_lock:
            self._sock.sendall(reply)

    def submit(self, urb: Any) -> None:
        """Queue ``urb`` behind the others for its endpoint; those of one endpoint keep their order."""
        key = (urb.ep, 0 if urb.ep == 0 else urb.direction)
        with self._lock:
            if len(self._pending) >= _MAX_PENDING:
                raise OSError(f"usbip client has {_MAX_PENDING} URBs waiting")
            self._pending[urb.seqnum] = urb
            waiting = self._queues.get(key)
            if waiting is None:
                waiting = self._queues[key] = queue.SimpleQueue()
                thread = threading.Thread(target=self._serve, args=(waiting,), name="usbip-urb", daemon=True)
                self._threads.append(thread)
                thread.start()
        waiting.put(urb)

    def unlink(self, seqnum: int, victim: int, devid: int) -> None:
        """Cancel the URB numbered ``victim``: it gets no reply of its own any more."""
        with self._lock:
            found = self._pending.pop(victim, None) is not None
        self.send(encode_ret_unlink(seqnum=seqnum, devid=devid, direction=0, ep=0,
                                    status=_ECONNRESET if found else 0))

    def close(self, timeout: float = 1.0) -> None:
        """Let the threads end; one inside the backend ends when that returns."""
        self._closed.set()
        with self._lock:
            self._pending.clear()
            queues, threads = list(self._queues.values()), list(self._threads)
        for waiting in queues:
            waiting.put(None)
        for thread in threads:
            thread.join(timeout=timeout)

    def _waits(self, urb: Any) -> bool:
        with self._lock:
            return self._pending.get(urb.seqnum) is urb

    def _serve(self, waiting: "queue.SimpleQueue[Any]") -> None:
        while not self._closed.is_set():
            urb = waiting.get()
            if urb is None:
                return
            response = self._run(urb)
            with self._lock:
                wanted = self._pending.get(urb.seqnum) is urb
                if wanted:
                    del self._pending[urb.seqnum]
            if response is None or not wanted:
                continue                        # unlinked meanwhile, and answered as such
            try:
                self.send(encode_ret_submit(
                    seqnum=urb.seqnum, devid=urb.devid, direction=urb.direction, ep=urb.ep,
                    status=response.status, actual_length=response.actual_length, data=response.data,
                    setup=urb.setup))
            except OSError as error:
                autocontrol_logger.info("usbip reply not sent: %r", error)
                return

    def _run(self, urb: Any) -> Optional[UrbResponse]:
        """The backend's answer to ``urb``, or ``None`` when it was unlinked first."""
        request = UrbRequest(
            seqnum=urb.seqnum, devid=urb.devid, direction=urb.direction, ep=urb.ep, setup=urb.setup,
            transfer_buffer=urb.transfer_buffer, transfer_buffer_length=urb.transfer_buffer_length)
        while self._waits(urb) and not self._closed.is_set():
            try:
                response = self._backend.submit_urb(request)
            except Exception as error:  # noqa: BLE001  # reason: a failing backend is a failed URB, not a dead endpoint
                autocontrol_logger.warning("usbip backend failed on endpoint %s: %r", urb.ep, error)
                return UrbResponse(status=_EPROTO, actual_length=0)
            # The backend's time limit is its own: on the wire a read waits
            # until the device answers or the client unlinks it.
            quiet = response.status == _ETIMEDOUT and urb.ep != 0 and urb.direction and not response.data
            if not quiet:
                return response
        return None


__all__ = ["UrbWorkers"]
