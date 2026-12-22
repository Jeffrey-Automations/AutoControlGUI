"""Shared, defensive helpers for this package's servers: binding, headers, bodies, replies, logs.

``http.server`` does not validate header values, so a client is free to send
``Content-Length: abc``. Every server in this package read it with a bare
``int(...)``, which raised ValueError *inside the handler thread*: the thread
died and the connection was closed with no response at all — the client saw a
reset instead of the 400 each server already had code to send.
"""
from http.server import ThreadingHTTPServer
import json
import os
import socket
import socketserver
import ssl
import sys
import time
from typing import Any, Callable, Optional, Protocol

from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.logging.logging_instance import autocontrol_logger


#: Whether a listener asks for ``SO_REUSEADDR``. POSIX needs it for a restarted
#: server to take its port back from connections in TIME_WAIT. On Windows that
#: works without it, and the option means something else there: two listeners
#: that both set it share one port, so a second server reported that it had
#: started and never saw a request.
REUSE_ADDRESS = os.name == "posix"
#: Connections that may wait to be accepted. ``socketserver`` allows five, which
#: a client opening its requests together fills; the rest were refused.
LISTEN_BACKLOG = 128


def allow_restart(listener: socket.socket) -> None:
    """Let a restarted server bind ``listener``'s port again, and never let two share it."""
    if REUSE_ADDRESS:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)


class LocalThreadingHTTPServer(ThreadingHTTPServer):
    """A ``ThreadingHTTPServer`` that never looks up its own name when it binds.

    ``HTTPServer.server_bind`` sets ``server_name`` to ``socket.getfqdn(host)``,
    a reverse DNS lookup of the bound address. Where that lookup has to time
    out, every server start waits for it: on a macos-15 GitHub runner the first
    ``getfqdn('127.0.0.1')`` of each process took 35 seconds (U-20261101-03).
    Nothing in this package reads ``server_name``, so it is the bound host.
    A port another server holds is refused on every platform (``REUSE_ADDRESS``).
    """

    allow_reuse_address = REUSE_ADDRESS
    request_queue_size = LISTEN_BACKLOG

    def server_bind(self) -> None:
        """Bind and record the address without resolving it."""
        socketserver.TCPServer.server_bind(self)  # NOSONAR python:S5332  # reason: loopback base; callers wrap TLS
        host, port = self.server_address[:2]
        self.server_name = host.decode() if isinstance(host, (bytes, bytearray)) else str(host)
        self.server_port = port

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Log one line for a client that left before its answer; a traceback for anything else."""
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionError, TimeoutError, ssl.SSLError)):
            autocontrol_logger.info("http: a client left before it was answered: %r", error)
            return
        super().handle_error(request, client_address)


# Sentinel for "the client did not give us a usable length". It is negative on
# purpose: every caller already rejects non-positive lengths, so an
# unparseable header flows into the exact same branch as a missing one and
# each server keeps its own policy (400, or an empty body).
INVALID_CONTENT_LENGTH = -1


class HeaderLookup(Protocol):
    """Anything that answers ``get(name)`` for one HTTP header.

    Deliberately not ``Mapping[str, str]``: ``http.server`` hands each
    handler an ``email.message.Message``, which is not a mapping over its
    keys and which matches header names case-insensitively — the property
    that makes ``Content-length`` work. Every caller here passes that.
    """

    def get(self, name: str, /) -> Any:
        """Return the header's value, or ``None`` when it is absent."""


def parse_content_length(headers: HeaderLookup) -> int:
    """Return the request's Content-Length, or ``INVALID_CONTENT_LENGTH``.

    Never raises: a malformed, signed, or absent header yields the sentinel.
    The value must be ASCII digits (RFC 9110 ``1*DIGIT``): ``int()`` alone
    also takes ``+5``, ``1_000`` and non-ASCII digits, which a proxy in
    front of the server may read differently.
    """
    raw = headers.get("Content-Length")
    if raw is None or str(raw).strip() == "":
        return 0
    text = str(raw).strip()
    if not (text.isascii() and text.isdigit()) or _has_conflicting_copy(headers, int(text)):
        return INVALID_CONTENT_LENGTH
    return int(text)


def _has_conflicting_copy(headers: HeaderLookup, length: int) -> bool:
    """Whether another Content-Length header disagrees with the first.

    RFC 9112 6.3 makes such a message's framing invalid: ``get`` returns the
    first copy only, and a proxy that honours the second one splits the
    stream somewhere else (request smuggling). Identical copies are fine.
    """
    get_all = getattr(headers, "get_all", None)
    if get_all is None:
        return False
    for value in get_all("Content-Length") or ():
        other = str(value).strip()
        if not (other.isascii() and other.isdigit()) or int(other) != length:
            return True
    return False


#: C0 and C1 controls, and the backslash that escapes them, written as
#: ``BaseHTTPRequestHandler.log_message`` writes them since Python 3.12.
_LOG_ESCAPES = {code: fr"\x{code:02x}" for code in (*range(0x20), *range(0x7F, 0xA0))}
_LOG_ESCAPES[ord("\\")] = r"\\"
_LOG_TABLE = str.maketrans(_LOG_ESCAPES)


def log_safe(text: str) -> str:
    """``text`` with its control characters escaped, for one access-log line.

    The stdlib's ``log_message`` escapes the request line; every server here
    overrides it, so a client could write a carriage return, a terminal
    escape sequence or a fake log line into the log before it authenticated.
    """
    return text.translate(_LOG_TABLE)


def wire_json_text(value: Any, *, default: Optional[Callable[[Any], Any]] = None) -> str:
    """``value`` as JSON text that always encodes as UTF-8.

    Non-ASCII text stays as it is unless the value holds a lone surrogate (a
    file name read with ``surrogateescape``, say). UTF-8 cannot encode that,
    so the reply was never sent and the connection dropped; the text is then
    ASCII-escaped as a whole, which JSON readers decode to the same value.
    Raises what ``json.dumps`` raises for a value it cannot serialise.
    """
    text = json.dumps(value, ensure_ascii=False, default=default)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return json.dumps(value, ensure_ascii=True, default=default)
    return text


def bearer_challenge(realm: str, authorization: Optional[str]) -> str:
    """The ``WWW-Authenticate`` value a 401 must carry (RFC 9110 15.5.2, RFC 6750 3).

    ``error="invalid_token"`` only when a Bearer token was sent; a request
    with none, or with another scheme, gets the bare challenge.
    """
    scheme = str(authorization or "").strip().partition(" ")[0]
    if scheme.lower() == "bearer":
        return f'Bearer realm="{realm}", error="invalid_token"'
    return f'Bearer realm="{realm}"'


#: Headers whose values are credentials (lower case): stripped from a redirect
#: to another origin, masked in logs and never written to a cassette.
CREDENTIAL_HEADERS = frozenset({
    "authorization", "proxy-authorization", "cookie", "set-cookie",
    "x-api-key", "x-auth-token",
})

#: Longest chunk-size or trailer line accepted, and most trailer lines.
_MAX_CHUNK_LINE = 1024
_MAX_TRAILERS = 64


class BodyReader(Protocol):
    """The part of a request's ``rfile`` a body reader uses."""

    def read(self, size: int = ..., /) -> bytes:
        """Read up to ``size`` bytes."""

    def readline(self, size: int = ..., /) -> bytes:
        """Read one line of at most ``size`` bytes."""


class ChunkedBodyError(AutoControlException):
    """A ``Transfer-Encoding: chunked`` body that is malformed or too large."""

    def __init__(self, message: str, too_large: bool = False) -> None:
        super().__init__(message)
        self.too_large = too_large


def is_chunked(headers: HeaderLookup) -> bool:
    """Whether the request body is sent with ``Transfer-Encoding: chunked``.

    Such a request has no Content-Length, so a server that only reads that
    header sees an empty body -- and answers 200 for data it never read.
    ``chunked`` has to be the final transfer coding (RFC 9112 6.1); a token
    that merely contains the word, such as ``xchunked``, is not it.
    """
    codings = str(headers.get("Transfer-Encoding") or "").split(",")
    return codings[-1].strip().lower() == "chunked"


def read_chunked_body(rfile: BodyReader, limit: int) -> bytes:
    """Decode a chunked request body from ``rfile``, refusing more than ``limit`` bytes.

    Raises :class:`ChunkedBodyError` (``too_large`` set for the limit) on a
    malformed or truncated stream. Trailer fields are read and discarded.
    """
    body = bytearray()
    while True:
        size = _chunk_size(rfile.readline(_MAX_CHUNK_LINE + 1))
        if size == 0:
            _skip_trailers(rfile)
            return bytes(body)
        if len(body) + size > limit:
            raise ChunkedBodyError("chunked body too large", too_large=True)
        chunk = rfile.read(size)
        if len(chunk) != size or rfile.readline(_MAX_CHUNK_LINE + 1).strip():
            raise ChunkedBodyError("truncated chunk")
        body += chunk


class RequestBodyError(AutoControlException):
    """A request body that is not read; ``status`` is the HTTP status to answer with."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def read_request_body(headers: HeaderLookup, rfile: BodyReader, limit: int) -> bytes:
    """The body of a request that must have one of at most ``limit`` bytes, however it is framed.

    Raises :class:`RequestBodyError`: 413 for a larger one, 400 for one that
    is empty or whose framing is broken. Some of the body may be unread then;
    see :func:`drop_unread_body`.
    """
    if is_chunked(headers):
        try:
            body = read_chunked_body(rfile, limit)
        except ChunkedBodyError as error:
            raise RequestBodyError(413 if error.too_large else 400, str(error)) from error
        if body:
            return body
        raise RequestBodyError(400, "the request body is empty")
    length = parse_content_length(headers)
    if length > limit:
        raise RequestBodyError(413, f"the request body is larger than {limit} bytes")
    if length <= 0:
        raise RequestBodyError(400, "invalid Content-Length")
    return rfile.read(length)


def declares_body(headers: HeaderLookup) -> bool:
    """Whether the request says it has a body, well framed or not."""
    return headers.get("Transfer-Encoding") is not None or str(headers.get("Content-Length") or "0").strip() != "0"


#: Seconds to wait for more of a body nobody reads, and for all of it.
_LINGER_IDLE_S, _LINGER_S = 1.0, 10.0


def drop_unread_body(connection: socket.socket, cap: int) -> None:
    """After a refusal was sent: end the answer, then drop up to ``cap`` bytes still coming in.

    Closing a socket with unread bytes resets the connection, and the client
    then sees that instead of the refusal: always on Windows, and whenever the
    rest arrives late elsewhere. How much is coming is not asked: after a bad
    ``Content-Length`` or a broken chunk nobody knows.
    """
    deadline = time.monotonic() + _LINGER_S
    try:
        connection.settimeout(_LINGER_IDLE_S)
        connection.shutdown(socket.SHUT_WR)
        while cap > 0 and time.monotonic() < deadline:
            received = connection.recv(65536)
            if not received:
                return
            cap -= len(received)
    except OSError as error:
        # A courtesy to the client's read of the refusal; it may have gone.
        autocontrol_logger.debug("http: unread body dropped early: %r", error)


def _chunk_size(line: bytes) -> int:
    if len(line) > _MAX_CHUNK_LINE or not line.endswith(b"\n"):
        raise ChunkedBodyError("malformed chunk-size line")
    token = line.split(b";", 1)[0].strip()
    if not token or token.lstrip(b"0123456789abcdefABCDEF"):
        raise ChunkedBodyError("malformed chunk size")
    return int(token, 16)


def _skip_trailers(rfile: BodyReader) -> None:
    for _ in range(_MAX_TRAILERS):
        if rfile.readline(_MAX_CHUNK_LINE + 1) in (b"\r\n", b"\n", b""):
            return
    raise ChunkedBodyError("too many trailer fields")
