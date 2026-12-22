"""Phase 3.3: TCP relay for WebRTC fallback / NAT-traversal failure.

When a viewer and host can't establish a direct peer-to-peer connection
(strict NAT, mobile carrier-grade NAT, hotel Wi-Fi), they can both
connect *outbound* to a relay that just pipes bytes between them.
This is the same mental model as a TURN server but TCP-only and
deliberately small — anything you can pump down a socket goes through.

Handshake (each connection sends this once, then raw bytes flow):

    byte[0]    = role (0x01 = host, 0x02 = viewer)
    byte[1:33] = session_id (32 ASCII chars, host and viewer agree
                 out-of-band — typically the host's 9-digit ID hex-padded)

The first connection for a session_id is parked until its partner
arrives; the second connection wires the two sockets together and
streams in both directions until either side closes.

Security note: the relay sees *encrypted* traffic only if the original
host has TLS configured. Operators who care should run the relay
behind TLS termination (nginx / Caddy) and pin certificates.
"""
from __future__ import annotations

import select
import socket
import threading
import time
from typing import Callable, Dict, Optional, Tuple

from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.http_headers import allow_restart
from je_auto_control.utils.logging.logging_instance import autocontrol_logger
from je_auto_control.utils.remote_desktop.socket_liveness import drop_dead_peer

_HANDSHAKE_BYTES = 33  # 1 role + 32 session_id
_ROLE_HOST = 0x01
_ROLE_VIEWER = 0x02
_BUFFER_SIZE = 64 * 1024
_HANDSHAKE_TIMEOUT_S = 30.0
# accept() 的輪詢間隔，用來定期檢查 _shutdown 旗標。
# How long accept() blocks before re-checking the _shutdown flag.
_ACCEPT_POLL_TIMEOUT_S = 0.5
_ACCEPT_RETRY_S = 0.1
# How long a pipe thread waits for readable data before re-checking the stop
# flag. A blocking recv() can only be woken by the opposite thread's
# dst.shutdown(); on some platforms/Python versions (observed on Linux +
# CPython 3.14) that shutdown does not reliably interrupt a recv() already
# parked on the same socket, so the join() hangs forever. Polling readability
# with select() guarantees the thread re-checks stop_event and exits.
_PIPE_POLL_TIMEOUT_S = 0.5


class RelayError(AutoControlException, RuntimeError):
    """Raised for handshake or pairing errors."""


def _read_exact(sock: socket.socket, length: int, deadline: Optional[float] = None) -> bytes:
    """Read exactly ``length`` bytes by ``deadline`` (monotonic) or raise ``OSError``.

    The deadline bounds the read as a whole: a socket timeout bounds each
    ``recv``, and a peer sending one byte at a time never reached it.
    """
    buf = bytearray()
    while len(buf) < length:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise socket.timeout("relay handshake timed out")
            sock.settimeout(remaining)
        chunk = sock.recv(length - len(buf))
        if not chunk:
            raise ConnectionError("relay peer closed during handshake")
        buf.extend(chunk)
    return bytes(buf)


def _send_all(dst: socket.socket, data: bytes, ended: Callable[[], bool]) -> bool:
    """Write all of ``data`` to non-blocking ``dst``; ``False`` when ended while it takes no more.

    A blocking ``sendall()`` to a peer that stopped reading saw no stop flag,
    so a stopped relay kept that session's threads and sockets.
    """
    view = memoryview(data)
    while view:
        try:
            _, writable, _ = select.select([], [dst], [], _PIPE_POLL_TIMEOUT_S)
        except ValueError:
            return False  # dst closed under us
        if writable:
            try:
                view = view[dst.send(view):]
            except BlockingIOError:
                continue
        elif ended():
            return False
    return True


def _pipe(src: socket.socket, dst: socket.socket,
          stop_event: threading.Event,
          server_stop: Optional[threading.Event] = None) -> None:
    """Forward bytes from ``src`` to ``dst`` until either closes or the server stops."""
    def ended() -> bool:
        return stop_event.is_set() or (server_stop is not None and server_stop.is_set())

    try:
        # The peer pipe's recv() on this socket is guarded by select() too.
        dst.setblocking(False)
        while not ended():
            # Wait for readability with a timeout instead of a bare blocking
            # recv() so the loop always circles back to re-check stop_event
            # even if a cross-thread shutdown() fails to wake the recv().
            try:
                readable, _, _ = select.select([src], [], [],
                                                _PIPE_POLL_TIMEOUT_S)
            except (OSError, ValueError):
                break  # src closed under us
            if not readable:
                continue
            try:
                data = src.recv(_BUFFER_SIZE)
            except BlockingIOError:
                continue  # readable no longer
            if not data or not _send_all(dst, data, ended):
                break
    except OSError:
        pass
    finally:
        stop_event.set()
        # Wake the opposite pipe thread: it is parked in a blocking recv()
        # on ``dst`` (its src), which the ``stop`` flag alone cannot
        # interrupt. Shutting ``dst`` down makes that recv() return EOF so
        # its join() completes instead of hanging forever and leaking the
        # thread plus both sockets.
        try:
            dst.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def _pair_and_pump(host_sock: socket.socket,
                   viewer_sock: socket.socket,
                   server_stop: Optional[threading.Event] = None) -> None:
    """Bridge two sockets in both directions on dedicated threads.

    ``server_stop`` ends the session with the relay: ``RelayServer.stop()``
    used to close only the listener and parked peers, and paired sessions
    kept forwarding.
    """
    stop = threading.Event()
    t1 = threading.Thread(
        target=_pipe, args=(host_sock, viewer_sock, stop, server_stop),
        name="relay-h2v", daemon=True,
    )
    t2 = threading.Thread(
        target=_pipe, args=(viewer_sock, host_sock, stop, server_stop),
        name="relay-v2h", daemon=True,
    )
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    for sock in (host_sock, viewer_sock):
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass


class RelayServer:
    """In-process TCP relay paired by 32-byte session ID."""

    def __init__(self, bind: str = "127.0.0.1", port: int = 0,
                 max_pending_sessions: int = 32, max_handshakes: int = 64) -> None:
        """``max_handshakes`` caps connections still sending their handshake; more are refused."""
        self._bind = bind
        self._requested_port = int(port)
        self._max_pending = int(max_pending_sessions)
        if int(max_handshakes) < 1:
            raise RelayError("max_handshakes must be at least 1")
        self._handshake_slots = threading.BoundedSemaphore(int(max_handshakes))
        self._listen_sock: Optional[socket.socket] = None
        self._accept_thread: Optional[threading.Thread] = None
        self._shutdown = threading.Event()
        # session_id -> (role, socket) waiting for the partner.
        # session id -> (role, socket, monotonic time it was parked)
        self._pending: Dict[bytes, Tuple[int, socket.socket, float]] = {}
        self._pending_lock = threading.Lock()
        self._port = 0

    @property
    def port(self) -> int:
        return self._port

    @property
    def is_running(self) -> bool:
        return self._listen_sock is not None and not self._shutdown.is_set()

    def start(self) -> None:
        if self.is_running:
            return
        # A fresh event per run, never clear() on the old one: a loop that
        # outlived stop()'s join would see it cleared and resume beside
        # the new run.
        self._shutdown = threading.Event()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        allow_restart(sock)
        sock.bind((self._bind, self._requested_port))
        sock.listen(self._max_pending)
        # 在發布 socket 前就設好 timeout：若留給 accept 執行緒自己設定，
        # stop() 可能搶先關閉 socket，導致 settimeout 拋出 WSAENOTSOCK。
        # Configure the socket here, on the owning thread, before publishing it.
        # Leaving this to the accept thread races with stop(): a close() landing
        # first makes settimeout raise WSAENOTSOCK (WinError 10038) outside any
        # handler, killing the thread with an unhandled exception.
        sock.settimeout(_ACCEPT_POLL_TIMEOUT_S)
        self._port = sock.getsockname()[1]
        self._listen_sock = sock
        self._accept_thread = threading.Thread(
            target=self._accept_loop, args=(self._shutdown,),
            name="relay-accept", daemon=True,
        )
        self._accept_thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        if self._listen_sock is None:
            return
        self._shutdown.set()
        try:
            self._listen_sock.close()
        except OSError:
            pass
        self._listen_sock = None
        with self._pending_lock:
            for _role, sock, _parked in self._pending.values():
                try:
                    sock.close()
                except OSError:
                    pass
            self._pending.clear()
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=timeout)
            self._accept_thread = None

    def _accept_loop(self, stop: threading.Event) -> None:
        # The timeout is already set by start(); touching the socket here would
        # reintroduce the shutdown race this loop is meant to survive.
        listen = self._listen_sock
        if listen is None:
            return
        while not stop.is_set():
            try:
                client_sock, _address = listen.accept()
            except socket.timeout:
                continue
            except OSError as error:
                if stop.is_set() or self._listen_sock is not listen:
                    return
                # An aborted connection is not the listener failing; ending
                # the loop left a relay that reads as running and pairs nobody.
                autocontrol_logger.info("relay accept failed: %r", error)
                stop.wait(_ACCEPT_RETRY_S)
                continue
            if not self._handshake_slots.acquire(blocking=False):
                autocontrol_logger.info("relay refusing connection: too many handshakes in progress")
                client_sock.close()
                continue
            threading.Thread(
                target=self._handle_client, args=(client_sock, True),
                name="relay-client", daemon=True,
            ).start()

    def _handle_client(self, client_sock: socket.socket, holds_slot: bool = False) -> None:
        """Read one handshake by a single deadline, then park or pair the peer."""
        try:
            handshake = _read_exact(client_sock, _HANDSHAKE_BYTES,
                                    time.monotonic() + _HANDSHAKE_TIMEOUT_S)
            client_sock.settimeout(None)
            drop_dead_peer(client_sock)
        except OSError as error:
            # ConnectionError already inherits from OSError.
            autocontrol_logger.info("relay handshake failed: %r", error)
            try:
                client_sock.close()
            except OSError:
                pass
            return
        finally:
            if holds_slot:
                self._handshake_slots.release()
        role = handshake[0]
        session_id = handshake[1:]
        if role not in (_ROLE_HOST, _ROLE_VIEWER):
            autocontrol_logger.info("relay bad role %#x", role)
            client_sock.close()
            return
        self._register_or_pair(role, session_id, client_sock)

    def _drop_departed_locked(self) -> None:
        """Forget parked peers that disconnected or waited past the TTL.

        An entry used to stay until its partner arrived or the relay stopped,
        so once ``max_pending_sessions`` peers had parked and gone, every new
        session was refused for good.
        """
        now = time.monotonic()
        # reason (suppression below): stale entries are deleted inside the loop, so it walks a snapshot
        for session_id, (_role, sock, parked) in list(self._pending.items()):  # NOSONAR python:S7504
            if now - parked > _PENDING_TTL_S or not _still_connected(sock):
                del self._pending[session_id]
                sock.close()

    def _register_or_pair(self, role: int, session_id: bytes,
                          client_sock: socket.socket) -> None:
        with self._pending_lock:
            if self._shutdown.is_set():
                # stop() closed every parked peer under this lock; one that
                # finished its handshake later stayed open for good.
                client_sock.close()
                return
            partner = self._pending.pop(session_id, None)
            if partner is not None and not _still_connected(partner[1]):
                partner[1].close()
                partner = None  # it left; this peer parks in its place
            if partner is None:
                self._drop_departed_locked()
                if len(self._pending) >= self._max_pending:
                    autocontrol_logger.info(
                        "relay rejecting session: pending table full",
                    )
                    client_sock.close()
                    return
                self._pending[session_id] = (role, client_sock, time.monotonic())
                return
        partner_role, partner_sock, _parked = partner
        if partner_role == role:
            autocontrol_logger.info(
                "relay role collision for session %r", session_id,
            )
            partner_sock.close()
            client_sock.close()
            return
        host_sock = client_sock if role == _ROLE_HOST else partner_sock
        viewer_sock = client_sock if role == _ROLE_VIEWER else partner_sock
        _pair_and_pump(host_sock, viewer_sock, self._shutdown)


_PENDING_TTL_S = 300.0


def _still_connected(sock: socket.socket) -> bool:
    """Whether a parked peer is still there (no EOF or error waiting to be read)."""
    try:
        readable, _, _ = select.select([sock], [], [], 0)
        if not readable:
            return True
        return sock.recv(1, socket.MSG_PEEK) != b""
    except (OSError, ValueError):
        return False


def encode_handshake(role: str, session_id: bytes) -> bytes:
    """Build the 33-byte handshake for ``role`` ("host" or "viewer")."""
    if role == "host":
        role_byte = _ROLE_HOST
    elif role == "viewer":
        role_byte = _ROLE_VIEWER
    else:
        raise RelayError(f"role must be 'host' or 'viewer', got {role!r}")
    if not isinstance(session_id, (bytes, bytearray)) \
            or len(session_id) != 32:
        raise RelayError("session_id must be exactly 32 bytes")
    return bytes([role_byte]) + bytes(session_id)


__all__ = ["RelayServer", "RelayError", "encode_handshake"]
