"""A USB/IP client has a read waiting on every input endpoint; the rest must not wait behind it."""
import socket
import struct
import threading
import time

import pytest

from je_auto_control.utils.usbip.backend import UrbBackend, UrbResponse
from je_auto_control.utils.usbip.protocol import CmdSubmit
from je_auto_control.utils.usbip.urb_workers import UrbWorkers


class _Keyboard(UrbBackend):
    """Endpoint 1 says nothing until ``typed`` is set; endpoint 0 answers at once."""

    def __init__(self):
        self.typed, self.polls = threading.Event(), 0

    def submit_urb(self, request):
        if request.ep == 0:
            return UrbResponse(0, 4, b"desc")
        self.polls += 1
        if self.typed.wait(0.05):
            return UrbResponse(0, 1, b"a")
        return UrbResponse(-110, 0)


def _urb(seqnum, ep, direction=1):
    return CmdSubmit(seqnum=seqnum, devid=1, direction=direction, ep=ep, transfer_flags=0,
                          transfer_buffer_length=8, start_frame=0, number_of_packets=0, interval=0,
                          setup=bytes(8), transfer_buffer=b"")


def _reply(sock):
    sock.settimeout(3.0)
    head = b""
    while len(head) < 48:
        head += sock.recv(48 - len(head))
    command, seqnum = struct.unpack("!II", head[:8])
    status, length = struct.unpack("!ii", head[20:28])
    return command, seqnum, status, sock.recv(length) if command == 3 and length else b""


@pytest.fixture
def link():
    client, server = socket.socketpair()
    backend = _Keyboard()
    workers = UrbWorkers(server, backend)
    yield client, workers, backend
    workers.close()
    client.close()
    server.close()


def test_a_control_request_is_answered_while_a_read_waits(link):
    client, workers, backend = link
    workers.submit(_urb(1, 1))
    workers.submit(_urb(2, 0))
    assert _reply(client) == (3, 2, 0, b"desc")
    time.sleep(0.2)
    backend.typed.set()
    assert _reply(client) == (3, 1, 0, b"a")          # the read outlived the backend's own time limit
    assert backend.polls > 1


def test_a_waiting_read_can_be_unlinked_and_gets_no_reply_of_its_own(link):
    client, workers, backend = link
    workers.submit(_urb(1, 1))
    workers.submit(_urb(2, 1))
    workers.unlink(3, 1, 1)
    assert _reply(client)[:3] == (4, 3, -104)
    backend.typed.set()
    assert _reply(client) == (3, 2, 0, b"a")
    workers.unlink(4, 2, 1)
    assert _reply(client)[:3] == (4, 4, 0)            # already answered


def test_a_backend_that_raises_fails_the_urb_and_not_the_endpoint(link, monkeypatch):
    client, workers, backend = link
    monkeypatch.setattr(backend, "submit_urb", lambda _request: 1 / 0)
    workers.submit(_urb(1, 2, 0))
    assert _reply(client)[:3] == (3, 1, -71)
    monkeypatch.undo()
    workers.submit(_urb(2, 0))
    assert _reply(client)[:3] == (3, 2, 0)
