"""The remote desktop with a user who takes their time, a link that breaks, and a host that says no."""
import json
import math
import os
import socket
import threading
import time
from pathlib import Path

import pytest

from je_auto_control.utils.remote_desktop import RemoteDesktopHost, RemoteDesktopViewer, ws_protocol
from je_auto_control.utils.remote_desktop.file_transfer import (
    FileReceiver, encode_begin, encode_end, new_transfer_id, receipt_for,
)
from je_auto_control.utils.remote_desktop.socket_liveness import drop_dead_peer
from je_auto_control.utils.remote_desktop.upload_receipts import UploadReceipts


def _wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


def _host(**options):
    host = RemoteDesktopHost(token="tok", bind="127.0.0.1", port=0, fps=20.0, frame_provider=lambda: b"frame",
                             input_dispatcher=lambda *_args: None, host_id="333222111", **options)
    host.start()
    return host


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "source.bin"
    path.write_bytes(b"upload\n" * 40000)
    return path


def test_an_upload_the_host_cannot_store_is_not_reported_as_sent(tmp_path, source):
    host = _host()
    (tmp_path / "a_file").write_bytes(b"")
    viewer = RemoteDesktopViewer("127.0.0.1", host.port, "tok")
    try:
        viewer.connect(timeout=5.0)
        refused = viewer.send_file(str(source), str(tmp_path / "a_file" / "below.bin"))
        stored = viewer.send_file(str(source), str(tmp_path / "stored.bin"))
        assert not refused.success
        assert refused.error
        assert stored.success
        assert stored.bytes_sent == source.stat().st_size
        assert (tmp_path / "stored.bin").read_bytes() == source.read_bytes()     # in place, not only sent
    finally:
        viewer.disconnect()
        host.stop(timeout=1.0)


def test_a_view_only_session_says_that_it_took_no_file(tmp_path, source):
    host = _host(on_pending_viewer=lambda _viewer: "view_only")
    viewer = RemoteDesktopViewer("127.0.0.1", host.port, "tok")
    try:
        viewer.connect(timeout=5.0)
        result = viewer.send_file(str(source), str(tmp_path / "never.bin"))
        assert not result.success
        assert "view-only" in result.error
        assert not (tmp_path / "never.bin").exists()
    finally:
        viewer.disconnect()
        host.stop(timeout=1.0)


def test_an_upload_ends_when_the_connection_does():
    uploads, sent = UploadReceipts(), []

    class Channel:
        def send_typed(self, kind, payload):
            sent.append((kind, payload))

    result = uploads.send(Channel(), os.path.abspath(__file__), "~/x", on_progress=None, cancelled=None,
                          connected=lambda: False)
    assert not result.success
    assert "connection" in result.error
    assert receipt_for(sent[0][1]) == result.transfer_id
    assert not uploads.settle(encode_end(result.transfer_id))         # over: a late answer is nobody's


def test_a_begin_without_a_receipt_or_that_cannot_be_read_asks_for_none():
    transfer = new_transfer_id()
    assert "receipt" not in json.loads(encode_begin(transfer, "x", 1))
    assert receipt_for(encode_begin(transfer, "x", 1)) is None
    assert receipt_for(encode_begin(transfer, "x", 1, receipt=True)) == transfer
    assert receipt_for(b"{}") is None
    assert receipt_for(b"\xff") is None


def test_a_receiver_reports_to_whoever_asked_once(tmp_path):
    receiver, told, transfer = FileReceiver(), [], new_transfer_id()
    receiver.report_to(transfer, lambda *args: told.append(args))
    receiver.handle_begin(encode_begin(transfer, str(tmp_path / "empty"), 0))
    receiver.handle_end(encode_end(transfer))
    assert [(args[0], args[1]) for args in told] == [(transfer, True)]


def test_a_viewer_waits_for_the_hosts_user_longer_than_for_the_network():
    def think(_viewer):
        time.sleep(0.95)
        return True

    host = _host(on_pending_viewer=think)
    viewer = RemoteDesktopViewer("127.0.0.1", host.port, "tok")
    try:
        viewer.connect(timeout=0.9)
        assert viewer.connected
    finally:
        viewer.disconnect()
        host.stop(timeout=1.0)


@pytest.mark.parametrize("cancel", [True, False])
def test_the_wait_for_the_hosts_user_ends_when_told_or_when_it_is_too_long(cancel):
    release = threading.Event()
    host = _host(on_pending_viewer=lambda _viewer: release.wait(5.0))
    viewer = RemoteDesktopViewer("127.0.0.1", host.port, "tok")
    try:
        if cancel:
            threading.Timer(0.3, viewer.cancel_connect).start()
        started = time.monotonic()
        with pytest.raises(ConnectionError if cancel else TimeoutError):
            viewer.connect(timeout=1.0, approval_timeout=60.0 if cancel else 1.0)
        assert time.monotonic() - started < 6.0
    finally:
        release.set()
        host.stop(timeout=1.0)


def test_the_first_picture_is_not_sent_twice():
    host, frames = _host(), []
    viewer = RemoteDesktopViewer("127.0.0.1", host.port, "tok", on_frame=frames.append)
    try:
        assert _wait_until(lambda: host._latest_seq == 1)
        viewer.connect(timeout=5.0)
        assert _wait_until(lambda: frames)
        assert not _wait_until(lambda: len(frames) > 1, timeout=0.4)         # the screen has not changed since
    finally:
        viewer.disconnect()
        host.stop(timeout=1.0)


def test_a_host_bounds_what_it_sends_a_viewer_that_stopped_reading(monkeypatch):
    from je_auto_control.utils.remote_desktop import host_client
    monkeypatch.setattr(host_client, "_SEND_TIMEOUT_S", 0.5)
    pictures = iter(range(1 << 30))
    host = RemoteDesktopHost(token="tok", bind="127.0.0.1", port=0, fps=60.0, input_dispatcher=lambda *_args: None,
                             frame_provider=lambda: b"%08d" % next(pictures) + bytes(2_000_000), host_id="333222111")
    host.start()
    viewer = RemoteDesktopViewer("127.0.0.1", host.port, "tok", on_frame=lambda _frame: hold.wait(20.0))
    hold = threading.Event()
    try:
        viewer.connect(timeout=5.0)
        assert _wait_until(lambda: host.connected_clients == 1)
        assert _wait_until(lambda: host.connected_clients == 0, timeout=15.0)
    finally:
        hold.set()
        viewer.disconnect()
        host.stop(timeout=2.0)


def test_the_channel_alone_times_a_viewers_writes():
    host = _host()
    viewer = RemoteDesktopViewer("127.0.0.1", host.port, "tok")
    try:
        viewer.connect(timeout=5.0)
        assert viewer._input_queue._stall_timeout_s == math.inf
    finally:
        viewer.disconnect()
        host.stop(timeout=1.0)


def test_a_connection_asks_the_system_to_notice_a_dead_peer():
    left, right = socket.socket(socket.AF_INET, socket.SOCK_STREAM), object()
    try:
        drop_dead_peer(left)
        assert left.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)
        if hasattr(socket, "TCP_KEEPIDLE"):
            assert 0 < left.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE) <= 30
        drop_dead_peer(right)                                               # a stand-in: nothing to set, no error
    finally:
        left.close()


@pytest.mark.parametrize("length", [0, 1, 3, 4, 5, 70001])
def test_masking_a_whole_payload_is_masking_each_byte(length):
    payload, key = bytes(index * 7 % 256 for index in range(length)), b"\x01\x80\xff\x3c"
    assert ws_protocol._xor(payload, key) == bytes(byte ^ key[index % 4] for index, byte in enumerate(payload))


def test_a_recording_keeps_its_time_when_frames_come_close_together(tmp_path):
    av = pytest.importorskip("av")
    from fractions import Fraction

    from je_auto_control.utils.remote_desktop.session_recorder import SessionRecorder
    target = Path(tmp_path / "close.mp4")
    recorder = SessionRecorder(str(target), fps=24)
    stamps = [0, 3000, 3300, 3300, 6000, 9100, 9400, 12000]    # 1/90000 s: two pairs within one 1/24 s, one repeated
    for pts in stamps:
        frame = av.VideoFrame(64, 64, "yuv420p")
        frame.pts, frame.time_base = pts, Fraction(1, 90000)
        recorder.write_frame(frame)
    assert recorder.is_active
    recorder.stop()
    with av.open(str(target)) as container:
        assert sum(1 for _frame in container.decode(video=0)) == len(set(stamps))
