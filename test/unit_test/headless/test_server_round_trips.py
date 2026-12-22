"""What a client of the MCP, REST and language servers sees at the edges of a request.

A tool went on running after its MCP client had hung up, a batch was refused,
a REST body over the limit ended in a reset connection, a broken action file
was "not found", and the language server answered a hover it had nothing for
with a value editors reject.
"""
import http.client
import http.server
import io
import json
import socket
import ssl
import sys
import threading
import time
from pathlib import Path

import pytest

from je_auto_control.utils.exception.exceptions import AutoControlJsonActionException
from je_auto_control.utils.http_headers import LocalThreadingHTTPServer
from je_auto_control.utils.json.json_file import read_action_json, read_executable_action_json
from je_auto_control.utils.mcp_server import _http_disconnect
from je_auto_control.utils.mcp_server._stateless import STATELESS_PROTOCOL_VERSION
from je_auto_control.utils.mcp_server.http_transport import DEFAULT_PATH, HttpMCPServer
from je_auto_control.utils.mcp_server.server import MCPServer
from je_auto_control.utils.mcp_server.tools import MCPTool
from je_auto_control.utils.mcp_server.tools._base import READ_ONLY

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "autocontrol-lsp"))


# --- MCP: a client that hangs up -----------------------------------------------------------------

class _Waiting:
    """A tool that runs until its call is cancelled, or for three seconds."""

    def __init__(self):
        self.started, self.ended, self.outcome = threading.Event(), threading.Event(), None

    def __call__(self, ctx):
        self.started.set()
        self.outcome = "cancelled" if ctx.cancelled_event.wait(3.0) else "ran to its end"
        self.ended.set()
        ctx.check_cancelled()
        return {}


@pytest.fixture
def waiting(monkeypatch):
    monkeypatch.setattr(_http_disconnect, "_POLL_S", 0.02)
    tool = _Waiting()
    server = HttpMCPServer(mcp=MCPServer(tools=[MCPTool(
        name="wait", description="d", input_schema={"type": "object"}, handler=tool,
        annotations=READ_ONLY)]), host="127.0.0.1", port=0)
    server.start()
    yield server, tool
    server.stop(timeout=2.0)


def _call_wait(server, accept, stateless=True):
    params = {"name": "wait", "arguments": {}}
    headers = {"Content-Type": "application/json", "Accept": accept}
    if stateless:
        params["_meta"] = {"io.modelcontextprotocol/protocolVersion": STATELESS_PROTOCOL_VERSION,
                           "io.modelcontextprotocol/clientInfo": {"name": "t", "version": "1"},
                           "io.modelcontextprotocol/clientCapabilities": {}}
        headers.update({"MCP-Protocol-Version": STATELESS_PROTOCOL_VERSION, "Mcp-Method": "tools/call",
                        "Mcp-Name": "wait"})
    connection = http.client.HTTPConnection(*server.address, timeout=5)
    connection.request("POST", DEFAULT_PATH, headers=headers, body=json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}))
    return connection


@pytest.mark.parametrize("accept", ["application/json", "application/json, text/event-stream"])
def test_hanging_up_cancels_a_stateless_call(waiting, accept):
    server, tool = waiting
    connection = _call_wait(server, accept)
    assert tool.started.wait(5)
    connection.close()
    assert tool.ended.wait(5)
    assert tool.outcome == "cancelled"


def test_hanging_up_is_not_a_cancellation_before_the_stateless_revision(waiting):
    server, tool = waiting
    connection = _call_wait(server, "application/json", stateless=False)
    assert tool.started.wait(5)
    connection.close()
    assert tool.ended.wait(5)
    assert tool.outcome == "ran to its end"


def test_a_client_that_waits_gets_its_answer(waiting):
    server, tool = waiting
    connection = _call_wait(server, "application/json")
    response = connection.getresponse()
    assert "result" in json.loads(response.read())
    assert tool.outcome == "ran to its end"
    connection.close()


def test_the_watcher_tells_a_silent_client_from_one_that_left():
    ours, theirs = socket.socketpair()
    with ours:
        assert not _http_disconnect.client_left(ours)
        theirs.sendall(b"next request")
        assert not _http_disconnect.client_left(ours)
        assert ours.recv(100) == b"next request"        # only looked at
        theirs.close()
        assert _http_disconnect.client_left(ours)
    assert _http_disconnect.client_left(ours)


def _record(kind, size):
    return bytes([kind, 3, 3]) + size.to_bytes(2, "big") + bytes(size)


@pytest.mark.parametrize("received,left", [
    (_record(21, 2), True), (_record(21, 26), True), (_record(23, 19), True),
    (_record(23, 300) + _record(23, 19), True), (_record(23, 300), False), (b"\x17\x03", False),
])
def test_a_tls_goodbye_is_recognised_without_decrypting_it(received, left):
    assert _http_disconnect._ends_tls(received) is left


@pytest.mark.parametrize("version", [ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3])
@pytest.mark.parametrize("polite", [True, False])
def test_a_tls_client_that_leaves_is_noticed(tmp_path, version, polite):
    x509 = pytest.importorskip("cryptography.x509")
    from datetime import datetime, timedelta, timezone

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "t")])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                   .serial_number(1).not_valid_before(now - timedelta(days=1))
                   .not_valid_after(now + timedelta(days=1)).sign(key, hashes.SHA256()))
    pem = tmp_path / "t.pem"
    pem.write_bytes(certificate.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    serving = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    serving.load_cert_chain(pem)
    asking = ssl.create_default_context(cafile=str(pem))
    asking.check_hostname = False
    asking.minimum_version = asking.maximum_version = version
    ours, theirs = socket.socketpair()
    accepted = []
    thread = threading.Thread(target=lambda: accepted.append(serving.wrap_socket(ours, server_side=True)))
    thread.start()
    client = asking.wrap_socket(theirs)
    thread.join(5)
    with accepted[0] as server:
        client.sendall(b"hello")
        assert server.recv(5) == b"hello"
        assert not _http_disconnect.client_left(server)
        if polite:
            client.settimeout(0.2)
            with pytest.raises(OSError):        # it waits for our goodbye, which does not come
                client.unwrap()
        else:
            client.close()
        assert _http_disconnect.client_left(server)
    client.close()


# --- MCP: batches ------------------------------------------------------------------------------------

_PING = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
_NOTE = {"jsonrpc": "2.0", "method": "notifications/initialized"}


def test_a_batch_is_answered_with_one_array():
    server = MCPServer(tools=[], concurrent_tools=True)
    replies = json.loads(server.handle_line(json.dumps(
        [_PING, _NOTE, {"jsonrpc": "2.0", "id": 2, "method": "nope"}, 7, [_PING]])))
    assert [(reply["id"], reply.get("error", {}).get("code")) for reply in replies] == [
        (1, None), (2, -32601), (None, -32600), (None, -32600)]
    assert server.handle_line(json.dumps([_NOTE, _NOTE])) is None


@pytest.mark.parametrize("batch", [[], [_PING, {"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {}}]])
def test_an_empty_batch_or_one_that_initializes_is_refused_whole(batch):
    assert json.loads(MCPServer(tools=[]).handle_line(json.dumps(batch)))["error"]["code"] == -32600


def test_a_tool_call_in_a_batch_is_answered_in_it():
    server = MCPServer(tools=[MCPTool(name="one", description="d", input_schema={"type": "object"},
                                      handler=lambda: 1, annotations=READ_ONLY)], concurrent_tools=True)
    call = {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "one", "arguments": {}}}
    assert [reply["id"] for reply in json.loads(server.handle_line(json.dumps([call, _PING])))] == [5, 1]


def test_batches_over_http(waiting):
    server, _tool = waiting
    connection = http.client.HTTPConnection(*server.address, timeout=5)
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    for batch, status in (([_PING, _NOTE], 200), ([_NOTE], 202)):
        connection.request("POST", DEFAULT_PATH, body=json.dumps(batch), headers=headers)
        response = connection.getresponse()
        body = response.read()
        assert response.status == status
        assert not body or [reply["id"] for reply in json.loads(body)] == [1]
    connection.close()


# --- REST ----------------------------------------------------------------------------------------------

@pytest.fixture
def rest():
    from je_auto_control.utils.rest_api.rest_server import RestApiServer
    server = RestApiServer(host="127.0.0.1", port=0, token="tok", enable_audit=False)
    server.start()
    yield server
    server.stop()


def _rest(server, method, path, body=None):
    connection = http.client.HTTPConnection(*server.address, timeout=10)
    try:
        connection.request(method, path, body=body, headers={"Authorization": "Bearer tok"},
                           encode_chunked=not isinstance(body, (bytes, type(None))))
        response = connection.getresponse()
        return response.status, response.getheader("Content-Length"), response.read()
    finally:
        connection.close()


def test_a_body_over_the_limit_is_answered_413_and_not_reset(rest):
    status, _length, body = _rest(rest, "POST", "/execute", b"x" * 3_000_000)
    assert status == 413
    assert "larger than 1000000 bytes" in json.loads(body)["error"]


def test_a_chunked_body_is_read(rest):
    status, _length, body = _rest(rest, "POST", "/execute", iter([b'{"actions":', b'[["AC_set_var", ',
                                                                  b'{"name": "a", "value": 1}]]}']))
    assert status == 200, body
    assert _rest(rest, "POST", "/execute", iter([b"x" * 600_000] * 2))[0] == 413


@pytest.fixture(params=["rest", "mcp", "webhook"])
def refusing(request, rest):
    """The address of each HTTP server of this package, and a path it answers."""
    if request.param == "rest":
        yield rest.address, "/execute"
    elif request.param == "mcp":
        server = HttpMCPServer(mcp=MCPServer(tools=[]), host="127.0.0.1", port=0)
        server.start()
        yield server.address, DEFAULT_PATH
        server.stop(timeout=2.0)
    else:
        from je_auto_control.utils.triggers.webhook_server import WebhookTriggerServer
        server = WebhookTriggerServer()
        yield server.start(host="127.0.0.1", port=0), "/none"
        server.stop()


@pytest.mark.parametrize("framing,sent", [
    (b"Content-Length: 2\r\nContent-Length: 40", b"[]" * 200), (b"Content-Length: x", b"y" * 300_000),
    (b"Transfer-Encoding: chunked", b"nope\r\n" + b"z" * 300_000), (b"Content-Length: 3000000", b"x" * 3_000_000),
], ids=["two lengths", "no number", "broken chunk", "too large"])
def test_a_refusal_reaches_a_client_that_is_still_sending(refusing, framing, sent):
    address, path = refusing
    with socket.create_connection(address, timeout=10) as client:
        client.sendall(b"POST %s HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer tok\r\n%s\r\n\r\n"
                       % (path.encode(), framing))
        time.sleep(0.1)     # the refusal is on its way before the body is
        client.sendall(sent)
        answer = b""
        while chunk := client.recv(65536):
            answer += chunk
    assert answer.split(b" ")[1] in (b"400", b"404", b"413")


@pytest.mark.parametrize("path", ["/health", "/metrics", "/dashboard"])
def test_head_answers_as_get_does_without_the_body(rest, path):
    status, length, body = _rest(rest, "HEAD", path)
    assert (status, body) == (200, b"")
    assert int(length) > 0


def test_a_client_that_left_is_one_log_line(capsys):
    server = LocalThreadingHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
    try:
        for error, reported in ((ConnectionResetError(), False), (ssl.SSLEOFError(), False), (KeyError("x"), True)):
            try:
                raise error
            except Exception:   # noqa: BLE001  # reason: handle_error reads the exception being handled
                server.handle_error(None, ("127.0.0.1", 1))
            assert ("Traceback" in capsys.readouterr().err) is reported
    finally:
        server.server_close()


# --- action files -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("read", [read_action_json, read_executable_action_json])
@pytest.mark.parametrize("content,said", [
    (b'[["AC_a"],\n ["AC_b"]', "not valid JSON: .*line 2 column 10"),
    (b'["\xff"]', "not UTF-8 text"), (b"[" * 200_000, "(nested too deeply|not valid JSON)"),
], ids=["syntax", "encoding", "nesting"])
def test_a_broken_action_file_is_not_called_missing(tmp_path, read, content, said):
    file = tmp_path / "broken.json"
    file.write_bytes(content)
    with pytest.raises(AutoControlJsonActionException, match=f"broken.json is {said}"):
        read(str(file))
    with pytest.raises(AutoControlJsonActionException, match="Cannot find JSON file: .*none.json"):
        read(str(tmp_path / "none.json"))


# --- the language server ---------------------------------------------------------------------------------------

_URI = "file:///w/a.ac.json"


def _lsp(*messages):
    from autocontrol_lsp.server.server import run
    given = b""
    for message in messages:
        body = message if isinstance(message, bytes) else json.dumps({"jsonrpc": "2.0", **message}).encode()
        given += b"Content-Length: %d\r\n\r\n%s" % (len(body), body)
    out = io.BytesIO()
    code = run(input_stream=io.BytesIO(given), output_stream=out)
    return code, [json.loads(part.split(b"\r\n\r\n", 1)[1])
                  for part in out.getvalue().split(b"Content-Length: ")[1:]]


def _open(text):
    return {"method": "textDocument/didOpen",
            "params": {"textDocument": {"uri": _URI, "version": 1, "text": text}}}


def _ask(method, msg_id, line=0, character=0):
    return {"id": msg_id, "method": method, "params": {
        "textDocument": {"uri": _URI}, "position": {"line": line, "character": character}}}


def test_a_hover_over_nothing_is_null_and_an_unknown_method_an_error():
    _code, (_diagnostics, nothing, unknown) = _lsp(
        _open("[]"), _ask("textDocument/hover", 1), _ask("textDocument/definition", 2))
    assert nothing == {"jsonrpc": "2.0", "id": 1, "result": None}
    assert unknown["error"]["code"] == -32601


def test_closing_a_file_clears_its_problems():
    _code, published = _lsp(_open("[["), {"method": "textDocument/didClose",
                                          "params": {"textDocument": {"uri": _URI}}})
    assert [bool(message["params"]["diagnostics"]) for message in published] == [True, False]
    assert published[1]["params"]["uri"] == _URI


def test_a_message_that_is_not_json_does_not_end_the_session(capsys):
    _code, replies = _lsp(b"{nope", b"[1]", {"id": 1, "method": "textDocument/hover", "params": [1]},
                          {"id": 2, "method": "shutdown"})
    assert [reply.get("error", {}).get("code") for reply in replies] == [-32700, -32600, -32603, None]
    assert "textDocument/hover failed" in capsys.readouterr().err
    assert replies[-1] == {"jsonrpc": "2.0", "id": 2, "result": None}


def test_exit_reports_whether_a_shutdown_came_first():
    assert _lsp({"id": 1, "method": "shutdown"}, {"method": "exit"})[0] == 0
    assert _lsp({"method": "exit"})[0] == 1


def _marked(text):
    """The text each problem of ``text`` is marked on."""
    from autocontrol_lsp.server.diagnostics import diagnostics_for
    rows = text.split("\n")
    marked = []
    for problem in diagnostics_for(text):
        start, end = problem["range"]["start"], problem["range"]["end"]
        assert start["line"] == end["line"]
        row = rows[start["line"]].encode("utf-16-le")
        marked.append(row[start["character"] * 2:end["character"] * 2].decode("utf-16-le"))
    return marked


@pytest.mark.parametrize("text,marked", [
    ('[\n  ["AC_screen_size"],\n  ["AC_nope", {}]\n]', ['["AC_nope", {}]']),
    ('{"n": [1, {"auto_control": 2}], "auto_control": [["AC_a"], ["AC_screen_size"] , 5]}', ['["AC_a"]', "5"]),
    ('[["AC_x", {\n"a": 1}]]', ['["AC_x", {']),
    ('["\U0001F600\U0001F600", x]', ["x"]),
    ('["\u2028", x]', ["x"]), ("", [""]), ("7", ["7"]), ("{}", ["{"]),
])
def test_a_problem_is_marked_where_it_is(text, marked):
    assert _marked(text) == marked


def test_lines_end_where_the_editor_ends_them():
    from autocontrol_lsp.server.documents import Position, TextDocument, position_at
    text = '["p\u2028q\x0c",\r\n"AC_one",\r"AC_two"]'
    document = TextDocument(uri=_URI, text=text)
    assert document.word_at(Position(1, 3)) == "AC_one"
    assert document.word_at(Position(2, 3)) == "AC_two"
    assert position_at(text, text.index("AC_two")) == {"line": 2, "character": 1}
