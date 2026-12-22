"""Files, feeds and replies as other programs write them. No Qt, no network beyond 127.0.0.1."""
import http.server
import json
import threading

import pytest

from je_auto_control.utils.clipboard_rich_formats.clipboard_rich_formats import rtf_to_text
from je_auto_control.utils.data_drift.data_drift import psi
from je_auto_control.utils.http_cassette.http_cassette import Cassette, CassetteMissError
from je_auto_control.utils.http_client.http_client import _decoded, build_call, http_request
from je_auto_control.utils.i18n_test.i18n_test import check_catalog
from je_auto_control.utils.license_policy.license_policy import evaluate_license, normalize_spdx
from je_auto_control.utils.optimistic.optimistic import check_if_match
from je_auto_control.utils.percentiles.percentiles import LatencyDigest
from je_auto_control.utils.pii_text.pii_text import detect_pii, redact_pii_text
from je_auto_control.utils.resilience.resilience import CircuitBreaker
from je_auto_control.utils.schema_compat.schema_compat import check_compatibility
from je_auto_control.utils.stats.stats import cohens_d, percentile
from je_auto_control.utils.timeseries.timeseries import ts_resample
from je_auto_control.utils.vuln_scan.vuln_scan import scan_components, version_key


# --- advisories ---------------------------------------------------------------

def _advisory(ecosystem, name, **extra):
    return {"id": name, "affected": [{"package": {"ecosystem": ecosystem, "name": name},
                                      "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}]}]}], **extra}


@pytest.mark.parametrize("component,ecosystem,osv_name", [
    ({"group": "org.apache.logging.log4j", "name": "log4j-core",
      "purl": "pkg:maven/org.apache.logging.log4j/log4j-core@2.14.1?type=jar"},
     "Maven", "org.apache.logging.log4j:log4j-core"),
    ({"group": "@angular", "name": "core", "purl": "pkg:npm/%40angular/core@10.0.0"}, "npm", "@angular/core"),
    ({"name": "core", "purl": "pkg:npm/%40angular/core@10.0.0"}, "npm", "@angular/core"),
    ({"name": "guzzle", "purl": "pkg:composer/guzzlehttp/guzzle@7.4.0"}, "Packagist", "guzzlehttp/guzzle"),
    ({"name": "jwt-go", "purl": "pkg:golang/github.com/dgrijalva/jwt-go@v3.2.0"}, "Go",
     "github.com/dgrijalva/jwt-go"),
    ({"group": "org.a", "name": "b", "ecosystem": "Maven"}, "Maven", "org.a:b"),
    ({"name": "PyYAML", "purl": "pkg:pypi/pyyaml@5.1"}, "PyPI", "pyyaml"),
])
def test_a_package_with_a_namespace_matches_its_own_advisory_only(component, ecosystem, osv_name):
    advisories = [_advisory(ecosystem, osv_name), _advisory(ecosystem, "core"), _advisory(ecosystem, "socket-io")]
    findings = scan_components([{"version": "1.0", **component}], advisories)
    assert [finding["id"] for finding in findings] == [osv_name]


def test_withdrawn_advisories_and_look_alike_names_do_not_match():
    component = {"name": "socket.io", "version": "1", "purl": "pkg:npm/socket.io@1"}
    assert scan_components([component], [_advisory("npm", "socket-io")]) == []
    assert scan_components([component], [_advisory("npm", "socket.io", withdrawn="2026-01-01T00:00:00Z")]) == []


def test_semver_identifiers_sort_numbers_below_words():
    order = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta", "1.0.0-beta.2", "1.0.0-beta.11",
             "1.0.0-rc.1", "1.0.0"]
    assert sorted(reversed(order), key=version_key) == order


# --- licences -----------------------------------------------------------------

@pytest.mark.parametrize("name,spdx", [
    ("GPL v3", "GPL-3.0-only"), ("GNU GPL v3", "GPL-3.0-only"), ("AGPLv3", "AGPL-3.0-only"),
    ("LGPLv2.1+", "LGPL-2.1-or-later"), ("GPL-3", "GPL-3.0-only"),
    ("GNU General Public License v3 or later (GPLv3+)", "GPL-3.0-or-later"),
    ("License :: OSI Approved :: GNU Lesser General Public License v3 (LGPLv3)", "LGPL-3.0-only"),
    ("License :: OSI Approved :: MIT License", "MIT"), ("Mozilla Public License 2.0 (MPL 2.0)", "MPL-2.0"),
])
def test_licence_names_as_packages_write_them(name, spdx):
    assert normalize_spdx(name) == spdx
    assert evaluate_license(name, deny=[spdx]) == "denied"
    assert evaluate_license(name, allow=[spdx]) == "allowed"


def test_a_deny_list_does_not_clear_a_name_it_cannot_compare():
    deny = ["GPL-3.0-only"]
    assert evaluate_license("GPL", deny=deny) == "unknown"
    assert evaluate_license("see the file COPYING", deny=deny) == "unknown"
    assert evaluate_license("MIT OR GPL", deny=deny) == "allowed"
    assert evaluate_license("MIT AND GPL", deny=deny) == "unknown"
    assert evaluate_license("GPL AND GPL-3.0-only", deny=deny) == "denied"
    assert evaluate_license("GPL", allow=["MIT"]) == "denied"
    assert evaluate_license("GPL") == "allowed"


# --- text ---------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("BE68539007547034 EUR 100", "[iban] EUR 100"),
    ("pay ES91 2100 0418 4502 0005 1332 BBVA", "pay [iban] BBVA"),
    ("BE68539007547034 DE89 3704 0044 0532 0130 00", "[iban] [iban]"),
    ("4111 1111 1111 1111 12/26 123", "[credit_card] 12/26 123"),
    ("4111111111111111 1226", "[credit_card] 1226"),
])
def test_a_number_is_masked_whatever_follows_it(text, expected):
    assert redact_pii_text(text, kinds=["iban", "credit_card"]) == expected


def test_a_row_of_small_numbers_is_no_card():
    row = " ".join(str(number) for number in range(10, 60))
    assert detect_pii(row, kinds=["credit_card"]) == [] or all(
        len(finding.value) > 16 for finding in detect_pii(row, kinds=["credit_card"]))


_BS = chr(92)


def _rtf(body):
    return "{" + body.replace("~", _BS) + "}"


@pytest.mark.parametrize("body,text", [
    ("~rtf1~ansi~ansicpg1252{~fonttbl~f0~fswiss Helvetica;}~f0 Hello~\nWorld~\n~\nEnd", "Hello\nWorld\n\nEnd"),
    ("~rtf1~ansi a~\r\nb", "a\nb"),
    ("~rtf1~trowd 100~cell 200~cell~row 300~cell 400~cell~row after~par", "100\t200\t\n300\t400\t\nafter\n"),
    ("~rtf1~ansi~deff0{~fonttbl{~f0 Arial;}{~f1~fcharset204 Arial CYR;}}Hi {~f1 ~'cf~'f0~'e8}~'e9",
     "Hi \u041f\u0440\u0438\u00e9"),
    ("~rtf1~ansi~deff0{~fonttbl{~f0~fcharset128 MS;}}~'82~'a0~plain ~'82~'a2", "\u3042\u3044"),
    ("~rtf1{~headerr HEAD}{~footerf FOOT}Body", "Body"),
])
def test_rtf_as_other_editors_write_it(body, text):
    assert rtf_to_text(_rtf(body)) == text


def test_printf_placeholders_count_and_keep_their_order():
    def mismatch(base, target):
        return check_catalog({"k": base}, {"k": target})["placeholder_mismatch"] == ["k"]
    assert mismatch("%s has %d files", "%d files of %s")
    assert mismatch("%s and %s", "%s")
    assert not mismatch("%1$s has %2$d files", "%2$d files of %1$s")
    assert not mismatch("%(who)s has %(n)d", "%(n)d of %(who)s")
    assert not mismatch("100% sure", "100% certain")


@pytest.mark.parametrize("text,locale,value", [
    ("1 234,56", "fr_FR", 1234.56), ("1\u00a0234,56", "fr_FR", 1234.56), ("12 345,67", "pl_PL", 12345.67),
    ("1'234.50", "de_CH", 1234.5), ("\u22121\u00a0234,5", "sv_SE", -1234.5), (" 1,234.50 ", "en_US", 1234.5),
])
def test_look_alike_separators_are_read(text, locale, value):
    pytest.importorskip("babel")
    from je_auto_control.utils.locale_parse.locale_parse import parse_decimal
    assert parse_decimal(text, locale) == value


# --- numbers ------------------------------------------------------------------

def test_drift_away_from_a_constant_or_mostly_zero_reference_shows():
    assert psi([5.0] * 100, [1000.0] * 100) > 1
    assert psi([5.0] * 100, [5.0] * 50) == 0
    mostly_zero = [0.0] * 80 + [float(value) for value in range(1, 21)]
    assert psi(mostly_zero, [float(value) for value in range(1, 101)]) > 1
    assert psi(mostly_zero, mostly_zero) == 0


@pytest.mark.parametrize("q", [7, 14, 28, 56])
def test_the_nearest_rank_is_not_pushed_up_by_rounding(q):
    values = [float(value) for value in range(1, 101)]
    assert percentile(values, q, method="nearest") == q
    digest = LatencyDigest()
    for value in values:
        digest.record(value)
    assert digest.percentile(q) == pytest.approx(q, rel=0.02)


def test_samples_on_the_grid_are_kept_at_unix_times():
    start = 1_700_000_000
    series = [(start + tenth / 10, float(tenth)) for tenth in range(10)]
    assert [value for _at, value in ts_resample(series, 0.1, fill=None)] == [float(tenth) for tenth in range(10)]


def test_two_different_constants_are_infinitely_far_apart():
    assert cohens_d([1, 1, 1], [2, 2]) == float("inf")
    assert cohens_d([2, 2], [1, 1]) == float("-inf")
    assert cohens_d([2, 2], [2, 2]) == 0.0


def test_changes_inside_objects_and_arrays_are_classified():
    old = {"type": "object", "properties": {
        "address": {"type": "object", "properties": {"city": {"type": "string"}, "zip": {"type": "string"}}},
        "orders": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "integer"}}}}}}
    new = json.loads(json.dumps(old))
    new["properties"]["address"]["required"] = ["zip"]
    new["properties"]["orders"]["items"]["properties"]["id"]["type"] = "string"
    report = check_compatibility(old, new, "backward")
    assert not report["compatible"]
    assert {change["path"] for change in report["breaking"]} == {"address.zip", "orders[].id"}
    assert check_compatibility(old, old, "full")["changes"] == []


# --- calls --------------------------------------------------------------------

def test_a_result_from_before_the_circuit_opened_does_not_close_it():
    now = [0.0]
    breaker = CircuitBreaker(failure_threshold=1, reset_timeout=10, clock=lambda: now[0])

    def slow():
        with pytest.raises(ValueError):
            breaker.call(lambda: (_ for _ in ()).throw(ValueError("down")))
        return "late"
    assert breaker.call(slow) == "late"
    assert breaker.state == "open"
    now[0] = 11
    assert breaker.call(lambda: "up") == "up"
    assert breaker.state == "closed"


def test_if_match_reads_a_list_of_tags():
    assert check_if_match(3, '"1", "3"')
    assert check_if_match(3, "*")
    assert not check_if_match(3, '"1", "2"')
    assert not check_if_match(3, 'W/"3"')
    assert not check_if_match(3, "")


def test_a_cassette_plays_repeated_calls_in_order_and_then_the_last():
    call = {"method": "GET", "url": "http://h/job", "headers": {}, "body": None}
    tape = Cassette()
    for status in ("pending", "pending", "done"):
        tape.record(call, {"status": 200, "json": {"state": status}})
    assert [tape.replay(call)["json"]["state"] for _ in range(4)] == ["pending", "pending", "done", "done"]
    with pytest.raises(CassetteMissError):
        tape.replay({**call, "url": "http://h/other"})


@pytest.mark.parametrize("body,content_type,text", [
    ("caf\u00e9".encode("latin-1"), "text/plain; charset=ISO-8859-1", "caf\u00e9"),
    ("\u4e2d\u6587".encode("big5"), 'text/html; charset="big5"', "\u4e2d\u6587"),
    (b"\xef\xbb\xbf{}", "application/json", "{}"),
    ("\u4e2d".encode(), "application/json", "\u4e2d"),
    ("\u4e2d".encode(), "text/plain; charset=nonsense", "\u4e2d"),
    (b"abc", "text/plain; charset=base64", "abc"),
])
def test_a_body_is_decoded_as_it_declares(body, content_type, text):
    assert _decoded(body, {"Content-Type": content_type}) == text


def test_a_url_outside_ascii_is_encoded_once():
    assert build_call("http://h/a b/\u8868?q=\u4e2d&x=%20")["url"] == "http://h/a%20b/%E8%A1%A8?q=%E4%B8%AD&x=%20"
    assert build_call("http://b\u00fccher.example:81/")["url"] == "http://xn--bcher-kva.example:81/"
    assert build_call("http://h/a%20b?x=[1]#f")["url"] == "http://h/a%20b?x=[1]#f"


@pytest.fixture
def redirecting():
    """A server that answers ``/<code>`` with that redirect to ``/end`` and ``/end`` with what it was sent."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def _answer(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            code = self.path.strip("/")
            self.send_response(int(code) if code.isdigit() else 200)
            if code.isdigit():
                self.send_header("Location", self.path if code == "302" and self.command == "OPTIONS" else "/end")
                reply = b""
            else:
                reply = f"{self.command} {body.decode()}".encode()
            self.send_header("X-Method", self.command)
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(reply)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _answer  # noqa: N815  # reason: http.server's names

        def log_message(self, *_args):
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("method,code,arrives", [
    ("POST", 307, "POST x"), ("POST", 308, "POST x"), ("POST", 302, "GET "), ("PUT", 301, "PUT x"),
    ("PATCH", 302, "PATCH x"), ("DELETE", 307, "DELETE x"), ("PUT", 303, "GET "),
])
def test_a_redirected_request_is_carried_out(redirecting, method, code, arrives):
    response = http_request(f"{redirecting}/{code}", method, data="x")
    assert (response["status"], response["ok"], response["text"]) == (200, True, arrives)


def test_a_redirected_head_stays_a_head_and_a_loop_is_not_ok(redirecting):
    assert http_request(f"{redirecting}/302", "HEAD")["headers"]["X-Method"] == "HEAD"
    loop = http_request(f"{redirecting}/302", "OPTIONS")
    assert (loop["status"], loop["ok"]) == (302, False)


# --- mail ---------------------------------------------------------------------

def test_refused_recipients_are_reported(monkeypatch, tmp_path):
    from je_auto_control.utils.email_send import email_sender
    sent = []

    class _Server:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def send_message(self, mime):
            sent.append(mime)
            return {"bad@x.test": (550, b"no such user")} if "bad@" in mime["To"] else {}

    monkeypatch.setattr(email_sender.smtplib, "SMTP", _Server)
    saved = tmp_path / "saved.eml"
    saved.write_bytes(b"Subject: inner\r\n\r\nbody\r\n")
    smtp = {"host": "h", "use_tls": False}
    message = {"sender": "a@x.test", "to": ["ok@x.test", "bad@x.test"], "attachments": [str(saved)]}
    assert email_sender.send_email(message, smtp) == {
        "sent": False, "to": "ok@x.test, bad@x.test", "subject": "", "refused": {"bad@x.test": "550 no such user"}}
    assert email_sender.send_email({**message, "to": "ok@x.test"}, smtp)["sent"] is True
    [attached] = sent[0].iter_attachments()
    assert attached.get_content_type() == "application/octet-stream"
    assert attached.get_content() == saved.read_bytes()


def _mail(*parts, attach=()):
    from email.message import EmailMessage
    mail = EmailMessage()
    mail["Subject"] = "s"
    kind, text = parts[0]
    mail.set_content(text, subtype=kind)
    for kind, text in parts[1:]:
        mail.add_alternative(text, subtype=kind)
    for item in attach:
        if isinstance(item, EmailMessage):
            mail.add_attachment(item)
        else:
            mail.add_attachment(item, maintype="text", subtype="csv", filename="a.csv")
    return mail


def test_the_body_of_a_mail_is_its_own_text():
    from je_auto_control.utils.triggers.email_trigger import _extract_text_body
    html = ("html", "<p>hi</p>\n")
    attached = _mail(("plain", "someone else's text"))
    assert _extract_text_body(_mail(html)) == "<p>hi</p>"
    assert _extract_text_body(_mail(html, attach=[b"a,b"])) == "<p>hi</p>"
    assert _extract_text_body(_mail(("plain", "hi\n"), html, attach=[b"a,b"])) == "hi"
    assert _extract_text_body(_mail(html, attach=[attached])) == "<p>hi</p>"


class _Client:
    def __init__(self, reply=None):
        self.calls, self.literal, self._reply = [], None, reply

    def uid(self, *args):
        self.calls.append((args, self.literal))
        self.literal = None
        return "OK", self._reply or [b"4 9"]


def test_a_fetch_the_server_sent_by_itself_is_not_the_message():
    from je_auto_control.utils.triggers.email_trigger import _fetch_message
    raw = b"Subject: real\r\n\r\nbody"
    ours = (b"3 (UID 11 BODY[] {22}", raw)
    message = _fetch_message(_Client([b"2 (FLAGS (\\Flagged))", ours, b")"]), "11")
    assert message is not None
    assert message["Subject"] == "real"
    other = (b"2 (UID 1 BODY[] {5}", b"Subject: other\r\n\r\n")
    message = _fetch_message(_Client([other, b")", ours, b")"]), "11")
    assert message is not None
    assert message["Subject"] == "real"
    assert _fetch_message(_Client([b"2 (FLAGS (\\Flagged))"]), "11") is None


def test_search_text_outside_ascii_is_sent_as_utf8():
    from je_auto_control.utils.triggers.email_trigger import _search_uids
    client = _Client()
    assert _search_uids(client, "UNSEEN") == ["4", "9"]
    _search_uids(client, 'UNSEEN SUBJECT "\u767c\u7968"')
    _search_uids(client, 'SUBJECT "\u767c\u7968" UNSEEN')
    assert client.calls == [
        (("SEARCH", "UNSEEN"), None),
        (("SEARCH", "CHARSET", "UTF-8", "UNSEEN SUBJECT"), "\u767c\u7968".encode()),
        (("SEARCH", "CHARSET", "UTF-8", 'SUBJECT "\u767c\u7968" UNSEEN'.encode()), None)]


# --- workbooks and codes --------------------------------------------------------

def test_a_workbook_that_understates_its_size_is_read_whole(tmp_path):
    pytest.importorskip("openpyxl")
    import zipfile
    from je_auto_control.utils.data_source.data_source import load_rows
    from je_auto_control.utils.office.office import read_workbook, write_workbook
    rows = [{"id": 1, "note": "a", "last": None}, {"id": 2, "note": None, "last": 3}]
    source, stale = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    write_workbook(str(source), rows)
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(stale, "w") as new:
        for name in old.namelist():
            data = old.read(name)
            if name.endswith("sheet1.xml"):
                assert b'<dimension ref="A1:C3"' in data
                data = data.replace(b'<dimension ref="A1:C3"', b'<dimension ref="A1"')
            new.writestr(name, data)
    assert read_workbook(str(source)) == read_workbook(str(stale)) == rows
    assert load_rows({"kind": "excel", "path": str(stale)}) == rows


def test_codes_come_back_as_text_whatever_their_encoding(monkeypatch):
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    from je_auto_control.utils.qr import qr

    class _Detector:
        def detectAndDecodeBytesMulti(self, _image):  # noqa: N802  # reason: OpenCV's name
            return True, ["\u6f22\u5b57".encode("cp932"), b"HELLO", b"", "\u4e2d".encode(),
                          "?q=\u4e2d\u6587".encode("cp932").decode("latin-1").encode()], None, None

    monkeypatch.setattr(cv2, "QRCodeDetector", _Detector)
    assert qr._default_decoder(np.zeros((4, 4, 3), np.uint8)) == ["\u6f22\u5b57", "HELLO", "\u4e2d", "?q=\u4e2d\u6587"]


_EAN_L = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"]
_EAN_PARITY = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"]


def _ean13(digits, module):
    np = pytest.importorskip("numpy")
    right = ["".join("1" if bit == "0" else "0" for bit in code) for code in _EAN_L]
    left = [_EAN_L[int(digit)] if parity == "L" else right[int(digit)][::-1]
            for digit, parity in zip(digits[1:7], _EAN_PARITY[int(digits[0])])]
    bars = "101" + "".join(left) + "01010" + "".join(right[int(digit)] for digit in digits[7:]) + "101"
    row = np.repeat(np.array([0 if bit == "1" else 255 for bit in "0" * 10 + bars + "0" * 10], np.uint8), module)
    return np.pad(np.tile(row, (60 * module, 1)), ((20, 20), (0, 0)), constant_values=255)


@pytest.mark.parametrize("module", [2, 3, 4, 6])
def test_a_barcode_is_read_at_any_print_size(module):
    pytest.importorskip("cv2")
    from je_auto_control.utils.barcode.barcode import read_barcodes
    image = _ean13("5901234123457", module)
    [found] = read_barcodes(image)
    assert found["text"] == "5901234123457"
    xs = [x for x, _y in found["points"]]
    assert 85 * module <= max(xs) - min(xs) <= 120 * module      # OpenCV's corners take in the quiet zone
