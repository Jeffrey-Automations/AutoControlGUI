"""A peer that stops reading cannot hold a viewer's write for ever, TLS included.

Real sockets on the loopback, no Qt. ``SO_SNDTIMEO`` alone passes the plain
cases and leaves the TLS ones blocked on Linux and macOS.
"""
import datetime
import socket
import ssl
import threading
import time

import pytest

from je_auto_control.utils.remote_desktop.bounded_writer import BoundedWriter
from je_auto_control.utils.remote_desktop.protocol import MessageType
from je_auto_control.utils.remote_desktop.transport import TcpMessageChannel, WsMessageChannel

_LIMIT_S = 0.4
_WAIT_S = 10.0
_CHUNK = b"x" * (2 * 1024 * 1024)


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    x509 = pytest.importorskip("cryptography.x509")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    signed = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
              .public_key(key.public_key()).serial_number(1)
              .not_valid_before(now - datetime.timedelta(days=1))
              .not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    path = tmp_path_factory.mktemp("tls") / "pair.pem"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption())
                     + signed.public_bytes(serialization.Encoding.PEM))
    return path


@pytest.fixture(params=["plain", "tls"])
def pair(request):
    """``(near, far)``: a connected pair with small buffers."""
    left, right = socket.socketpair()
    for end in (left, right):
        end.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 32 * 1024)
    if request.param == "tls":
        serving = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        serving.load_cert_chain(request.getfixturevalue("certificate"))
        trusting = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        trusting.check_hostname, trusting.verify_mode = False, ssl.CERT_NONE
        served = []
        accept = threading.Thread(target=lambda: served.append(serving.wrap_socket(right, server_side=True)),
                                  daemon=True)
        accept.start()
        left = trusting.wrap_socket(left)
        accept.join(_WAIT_S)
        right = served[0]
    yield left, right
    left.close()
    right.close()


def _in_thread(call):
    """Run ``call``; return ``(finished, error, seconds)`` without hanging the suite."""
    outcome = []

    def run():
        started = time.monotonic()
        try:
            call()
            outcome.append((None, time.monotonic() - started))
        except Exception as error:  # noqa: BLE001  # reason: handed to the test, which judges it
            outcome.append((error, time.monotonic() - started))
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(_WAIT_S)
    return (True, *outcome[0]) if outcome else (False, None, _WAIT_S)


def _watchdogs():
    return [thread for thread in threading.enumerate() if thread.name == "rd-send-watchdog"]


@pytest.mark.parametrize("make", [TcpMessageChannel, lambda sock: WsMessageChannel(sock, mask_outgoing=False)],
                         ids=["tcp", "websocket"])
def test_a_write_nobody_reads_ends_the_connection(pair, make):
    near, far = pair
    channel = make(near)
    channel.limit_sends(_LIMIT_S)

    def send_until_refused():
        for _ in range(16):     # Windows takes the first one whole, whatever its size
            channel.send_typed(MessageType.CLIPBOARD, _CHUNK)
    finished, error, _seconds = _in_thread(send_until_refused)
    assert finished, "the write is still waiting for a peer that does not read"
    assert isinstance(error, TimeoutError)
    # Half a message is on the wire: nothing may follow it.
    with pytest.raises(OSError):
        channel.send_typed(MessageType.PING, b"")
    channel.close()


class _RefusingSocket:
    """A socket whose write ends with ``error`` after ``seconds``, as Windows ends one at ``SO_SNDTIMEO``."""

    def __init__(self, error, seconds):
        self._error, self._seconds = error, seconds

    def sendall(self, _data):
        time.sleep(self._seconds)
        raise self._error


@pytest.mark.parametrize("waited, expected", [(0.2, TimeoutError), (0.0, ssl.SSLEOFError)], ids=["limit", "at-once"])
def test_a_write_the_system_ended_at_the_limit_is_a_timeout_whatever_ssl_calls_it(monkeypatch, waited, expected):
    """Python 3.11.9's ssl says ``EOF occurred in violation of protocol`` where later ones say ``timed out``."""
    from je_auto_control.utils.remote_desktop import bounded_writer
    monkeypatch.setattr(bounded_writer, "set_send_timeout", lambda _sock, _seconds: None)
    writer = BoundedWriter(_RefusingSocket(ssl.SSLEOFError(8, "EOF occurred in violation of protocol"), waited), 0.2)
    monkeypatch.setattr(writer, "_shut_down", lambda: None)
    with pytest.raises(OSError) as caught:
        writer.sendall(b"x")
    assert type(caught.value) is expected


def test_a_slow_reader_is_not_a_stalled_one(pair):
    near, far = pair
    payload = b"y" * (1024 * 1024)
    got = bytearray()

    def read_slowly():
        while len(got) < len(payload):
            chunk = far.recv(64 * 1024)
            if not chunk:
                return
            got.extend(chunk)
            time.sleep(0.04)
    reader = threading.Thread(target=read_slowly, daemon=True)
    reader.start()
    writer = BoundedWriter(near, _LIMIT_S)
    finished, error, _seconds = _in_thread(lambda: writer.sendall(payload))
    reader.join(_WAIT_S)
    writer.stop()
    assert finished
    assert error is None
    assert bytes(got) == payload


def test_reads_keep_waiting_past_the_limit(pair):
    near, far = pair
    writer = BoundedWriter(near, 0.1)
    assert near.gettimeout() is None
    late = threading.Timer(0.5, far.sendall, args=(b"late",))
    late.start()
    finished, error, _seconds = _in_thread(lambda: near.recv(4))
    late.join()
    writer.stop()
    assert finished
    assert error is None


def test_the_watchdog_ends_with_its_channel(pair):
    before = len(_watchdogs())
    channel = TcpMessageChannel(pair[0])
    channel.limit_sends(_LIMIT_S)
    channel.limit_sends(_LIMIT_S)
    assert len(_watchdogs()) - before == int(isinstance(pair[0], ssl.SSLSocket))
    channel.close()
    deadline = time.monotonic() + _WAIT_S
    while len(_watchdogs()) > before and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(_watchdogs()) == before
