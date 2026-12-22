"""What a server started from the command line tells its user, and how it ends.

``start-rest`` made a random token and told nobody; two HTTP servers shared one
port on Windows, where the second never saw a request; ``start-server`` kept
running after ``quit_server`` had closed it; and a termination request left the
token file behind. Loopback sockets only.
"""
import os
import signal
import socket
import subprocess  # nosec B404  # reason: runs this interpreter only
import sys
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from je_auto_control import cli
from je_auto_control.utils.http_headers import LISTEN_BACKLOG, LocalThreadingHTTPServer
from je_auto_control.utils.rest_api.rest_server import RestApiServer
from je_auto_control.utils.rest_api.token_file import default_token_path, published_token
from je_auto_control.utils.socket_server.auto_control_socket_server import (
    TCPServer, start_autocontrol_socket_server,
)
from je_auto_control.utils.socket_server.socket_client import send_socket_command

REPO = Path(__file__).resolve().parents[3]
_WAIT = 30.0


def _status(port, token):
    # A loopback URL built from the port the server under test reported.
    request = Request(f"http://127.0.0.1:{port}/screen_size",  # NOSONAR python:S5332  # reason: loopback test server
                      headers={"Authorization": f"Bearer {token}"})
    with urlopen(request, timeout=10) as reply:  # nosec B310  # reason: the literal http loopback URL above
        return reply.status


# --- the token ---------------------------------------------------------------------------

def test_start_rest_names_a_file_with_the_token_it_accepts(monkeypatch, tmp_path, capsys):
    path = tmp_path / "rest.token"
    seen = {}

    def _serve_once(shutdown, **_kwargs):
        lines = capsys.readouterr().out.splitlines()
        assert lines[1] == f"REST API token file: {path}"
        token = path.read_text(encoding="utf-8").strip()
        assert token not in "\n".join(lines), "the token itself is not printed"
        seen["status"] = _status(int(lines[0].rsplit(":", 1)[1]), token)
        shutdown()

    monkeypatch.delenv("AC_TOKEN", raising=False)
    monkeypatch.delenv("JE_AUTOCONTROL_RBAC_USERS", raising=False)
    monkeypatch.setattr(cli, "_run_until_signal", _serve_once)
    assert cli.main(["start-rest", "--port", "0", "--token-file", str(path)]) == 0
    assert seen["status"] == 200
    assert not path.exists(), "removed when the server stopped"


@pytest.mark.parametrize("argument, environment, expected", [
    (["--token", "from-flag"], "from-env", "from-flag"), ([], "from-env", "from-env")])
def test_start_rest_takes_its_token_from_the_flag_then_the_environment(
        monkeypatch, tmp_path, argument, environment, expected):
    path = tmp_path / "rest.token"
    seen = []
    monkeypatch.setenv("AC_TOKEN", environment)
    monkeypatch.delenv("JE_AUTOCONTROL_RBAC_USERS", raising=False)
    monkeypatch.setattr(cli, "_run_until_signal",
                        lambda shutdown, **_kwargs: seen.append(path.read_text(encoding="utf-8").strip()))
    assert cli.main(["start-rest", "--port", "0", "--token-file", str(path), *argument]) == 0
    assert seen == [expected]


def test_no_shared_token_is_published_when_users_have_their_own(tmp_path):
    from je_auto_control.utils.rbac.users import UserStore
    server = RestApiServer(port=0, enable_audit=False, user_store=UserStore(tmp_path / "users.json"))
    server.start()
    try:
        with published_token(server, tmp_path / "rest.token") as written:
            assert written is None
        assert not (tmp_path / "rest.token").exists()
    finally:
        server.stop()


def test_the_default_token_file_belongs_to_one_port():
    assert default_token_path(9939).name == "rest_server_9939.token"


# --- the port ----------------------------------------------------------------------------

def test_a_second_http_server_is_refused_the_port_of_the_first():
    first = RestApiServer(port=0, enable_audit=False)
    first.start()
    try:
        second = RestApiServer(port=first.address[1], enable_audit=False)
        with pytest.raises(OSError):
            second.start()
    finally:
        first.stop()


def test_a_second_remote_desktop_host_is_refused_the_port_of_the_first():
    from je_auto_control.utils.remote_desktop.host import RemoteDesktopHost
    first = RemoteDesktopHost(token="t", bind="127.0.0.1", port=0, frame_provider=lambda: b"")
    first.start()
    try:
        second = RemoteDesktopHost(token="t", bind="127.0.0.1", port=first.port, frame_provider=lambda: b"")
        with pytest.raises(OSError):
            second.start()
    finally:
        first.stop()


def test_a_restarted_server_gets_its_port_back():
    """With a client still connected to the old one, whose connection keeps the port busy."""
    first = start_autocontrol_socket_server("127.0.0.1", 0, require_auth=False)
    port = first.server_address[1]
    with socket.create_connection(("127.0.0.1", port), timeout=5):
        first.shutdown()
        first.server_close()
        second = start_autocontrol_socket_server("127.0.0.1", port, require_auth=False)
    second.shutdown()
    second.server_close()


def test_many_connections_may_wait_to_be_accepted():
    assert LocalThreadingHTTPServer.request_queue_size == TCPServer.request_queue_size == LISTEN_BACKLOG
    server = TCPServer(("127.0.0.1", 0), None)     # nobody accepts
    waiting = []
    try:
        for _ in range(40):
            waiting.append(socket.create_connection(server.server_address, timeout=5))
    finally:
        for connection in waiting:
            connection.close()
        server.server_close()


# --- the end -----------------------------------------------------------------------------

def _start(*args, home):
    env = {**os.environ, "PYTHONPATH": str(REPO), "HOME": str(home), "USERPROFILE": str(home),
           "JE_AUTOCONTROL_FAKE_BACKEND": "1", "JE_AUTOCONTROL_LOG_FILE": os.devnull}
    env.pop("JE_AUTOCONTROL_RBAC_USERS", None)
    env.pop("PYTHONUNBUFFERED", None)      # the two lines have to arrive while the server runs
    process = subprocess.Popen(  # nosec B603  # nosemgrep  # reason: this interpreter, literal arguments
        [sys.executable, "-m", "je_auto_control.cli", *args], env=env, stdout=subprocess.PIPE, text=True)
    watchdog = threading.Timer(_WAIT * 2, process.kill)
    watchdog.daemon = True
    watchdog.start()
    port = int(process.stdout.readline().rsplit(":", 1)[1])
    path = Path(process.stdout.readline().split(": ", 1)[1].strip())
    return process, port, path, watchdog


def test_quit_server_ends_the_command_that_started_it(tmp_path):
    process, port, path, watchdog = _start("start-server", "--port", "0", home=tmp_path)
    try:
        assert send_socket_command("quit_server", port=port, token_path=path) == []
        assert process.wait(timeout=_WAIT) == 0
        assert not path.exists()
    finally:
        watchdog.cancel()
        process.kill()
        process.stdout.close()


def test_a_closed_server_has_no_token_file(tmp_path, monkeypatch):
    """The command ends its process once ``is_closed``, which came before the file was gone."""
    from je_auto_control.utils.socket_server import auto_control_socket_server as module
    path = tmp_path / "t.token"
    server = module.start_autocontrol_socket_server("127.0.0.1", 0, token_path=path)
    closed_first = []
    remove = module.remove_token_file
    monkeypatch.setattr(module, "remove_token_file",
                        lambda *args: (closed_first.append(server.is_closed), remove(*args)))
    server.shutdown()
    server.server_close()
    server.server_close()
    assert closed_first == [False]
    assert server.is_closed
    assert not path.exists()


@pytest.mark.skipif(os.name != "posix", reason="Windows has no termination request a process can handle")
@pytest.mark.parametrize("command", ["start-server", "start-rest"])
def test_a_termination_request_removes_the_token_file(command, tmp_path):
    process, _port, path, watchdog = _start(command, "--port", "0", home=tmp_path)
    try:
        assert path.exists()
        process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=_WAIT) == 0
        assert not path.exists()
    finally:
        watchdog.cancel()
        process.kill()
        process.stdout.close()


def test_the_wait_ends_when_the_server_reports_that_it_is_finished():
    calls = []
    before = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}
    try:
        started = time.monotonic()
        cli._run_until_signal(lambda: calls.append("shutdown"), finished=lambda: True)
        assert calls == ["shutdown"]
        assert time.monotonic() - started < 5
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
