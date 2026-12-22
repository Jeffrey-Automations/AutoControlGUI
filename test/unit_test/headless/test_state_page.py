"""A program's state page: what is read is one whole state, from the launched program, or a reason why not.

Writers in Python and, where a compiler is found, in C publish without pause while the page is read: no
read may mix two states. A page with another token, format, length or checksum is refused, whatever it holds.
"""
import os
import shutil
import subprocess  # nosec B404  # reason: writers and a compiler are started from literal argv lists
import sys
import threading
import time
from pathlib import Path

import pytest

from je_auto_control.utils.background_desktop._states import ProgramStates, holds
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.process_memory.models import FailureReason
from je_auto_control.utils.state_page import StatePage, StatePageError, StatePublisher, publish_state, publisher

_HEADER_FOLDER = Path(publisher.__file__).parent
_WRITER = Path(__file__).resolve().parents[2] / "fixtures" / "state_page" / "state_writer.c"
_PYTHON_WRITER = """
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("publisher", sys.argv[1])
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)
page, number, last = publisher.StatePublisher("writer", 3), 0, False
while not last:
    number += 1
    last = number % 64 == 0 and os.path.exists(sys.argv[2])
    page.publish({"number": number, "twin": number, "filler": chr(97 + number % 26) * (number % 500), "last": last})
"""


@pytest.fixture
def page(tmp_path, monkeypatch):
    folder = tmp_path / "page-folder"
    folder.mkdir()
    made = StatePage(str(folder))
    for name, value in made.environment.items():
        monkeypatch.setenv(name, value)
    yield made
    made.close()


def _reason(call, *arguments, **named):
    with pytest.raises(StatePageError) as caught:
        call(*arguments, **named)
    return caught.value.reason


# --- publishing and reading --------------------------------------------------

def test_a_published_state_is_read_with_its_schema_revision_and_writer(page):
    writer = StatePublisher("editor", 2)
    assert writer.enabled
    assert writer.publish({"screen": "map", "count": 3, "saved": True, "note": "中文 \x00", "none": None})
    state = page.read()
    assert (state.schema, state.version, state.revision, state.program) == ("editor", 2, 1, os.getpid())
    assert state.fields == {"screen": "map", "count": 3, "saved": True, "note": "中文 \x00", "none": None}
    writer.close()


def test_the_revision_grows_with_a_change_and_only_with_one(page):
    writer = StatePublisher()
    writer.publish({"step": 1})
    writer.publish({"step": 1})
    assert page.read().revision == 1
    writer.publish({"step": 2})
    assert page.read().revision == 2
    writer.publish({"step": True})                      # equal to 1 in Python, another state all the same
    assert (page.read().revision, page.read().fields) == (3, {"step": True})
    writer.close()


def test_without_a_page_publishing_does_nothing(monkeypatch):
    monkeypatch.delenv(publisher.PAGE_VARIABLE, raising=False)
    monkeypatch.delenv(publisher.TOKEN_VARIABLE, raising=False)
    assert publish_state({"screen": "map"}) is False
    assert not StatePublisher().enabled


def test_a_page_whose_reader_has_gone_is_no_page(page):
    page.close()
    assert not StatePublisher().enabled


def test_the_shared_publisher_writes_to_the_page_of_its_environment(page):
    assert publish_state({"screen": "map"}, schema="shared", version=4) is True
    assert (page.read().schema, page.read().version) == ("shared", 4)
    publisher._shared.popitem()[1].close()


@pytest.mark.parametrize("fields", [{}, [], {"a b": 1}, {"": 1}, {"x": 1.5}, {"x": [1]}, {"x": 1 << 63},
                                    {str(number): number for number in range(65)}])
def test_fields_that_are_not_plain_and_bounded_are_refused(page, fields):
    writer = StatePublisher()
    with pytest.raises(ValueError):
        writer.publish(fields)
    assert _reason(page.read) is FailureReason.UNSUPPORTED      # nothing was written
    writer.close()


def test_a_state_too_big_for_the_page_is_refused_and_the_last_one_stays(page):
    writer = StatePublisher()
    writer.publish({"step": 1})
    with pytest.raises(ValueError, match="the page holds"):
        writer.publish({"text": "x" * (1 << 17)})
    assert page.read().fields == {"step": 1}
    writer.close()


@pytest.mark.parametrize("schema, version", [("", 1), ("a b", 1), ("x" * 65, 1), ("x", -1), ("x", 1 << 32),
                                             ("x", True), (None, 1)])
def test_a_schema_that_does_not_fit_the_page_is_refused(schema, version):
    with pytest.raises(ValueError):
        StatePublisher(schema, version)


# --- what is refused ---------------------------------------------------------

def _overwrite(page, at, data):
    with open(page.environment[publisher.PAGE_VARIABLE], "r+b") as file:
        file.seek(at)
        file.write(data)


@pytest.fixture
def written(page):
    writer = StatePublisher("editor", 1)
    writer.publish({"screen": "map"})
    writer.close()
    return page


def test_nothing_published_yet_is_said_to_be_so(page):
    assert _reason(page.read) is FailureReason.UNSUPPORTED


@pytest.mark.parametrize("at, data", [
    (publisher.SEQUENCE_AT, b"\x03"),                               # a writer killed half way
    (publisher.SEQUENCE_AT, b"\x04"),                               # a revision its checksum does not cover
    (publisher.LENGTH_AT, b"\x05"),                                 # cut short
    (publisher.LENGTH_AT, b"\xff\xff\xff\x7f"),                     # past the page's end
    (publisher.CRC_AT, b"\x00\x00\x00\x00"),
    (publisher.HEADER.size + 2, b"X"),                              # other fields under the same header
    (8, b"\x00" * 32),                                              # another token without its checksum
    (0, b"ACSTATE2"),
])
def test_a_state_that_does_not_hold_together_is_never_returned(written, at, data):
    _overwrite(written, at, data)
    assert _reason(written.read, settle=0.02) is FailureReason.INCONSISTENT_SNAPSHOT


def _forge(page, magic=publisher.MAGIC, token=None, body=b'{"screen":"map"}', schema=b"editor"):
    token = bytes.fromhex(page.environment[publisher.TOKEN_VARIABLE]) if token is None else token
    header = publisher.HEADER.pack(magic, token, schema, 1, 77, 2, len(body), 0)
    checksum = publisher.page_checksum(header, body).to_bytes(4, "little")
    _overwrite(page, 0, header[:publisher.CRC_AT] + checksum + body)


def test_a_whole_state_with_another_token_is_not_the_launched_programs(page):
    _forge(page)
    assert page.read().program == 77                    # the forgery itself is sound
    _forge(page, token=b"\x01" * 32)
    assert _reason(page.read) is FailureReason.TARGET_CHANGED


def test_an_unknown_format_is_refused(page):
    _forge(page, magic=b"ACSTATE2")
    assert _reason(page.read) is FailureReason.UNSUPPORTED


@pytest.mark.parametrize("body", [b"[1]", b"{}", b"{", b'{"x":1.5}', b'{"x":{"y":1}}', b"\xff\xfe", b"[" * 60000],
                         ids=["list", "empty", "cut", "fraction", "nested", "not-text", "deep"])
def test_fields_that_are_not_plain_are_refused_without_being_quoted(page, body):
    _forge(page, body=body)
    with pytest.raises(StatePageError) as caught:
        page.read()
    assert caught.value.reason is FailureReason.DECODE_FAILED
    assert str(caught.value) == "the program's state is not an object of plain fields"


def test_a_closed_page_is_deleted_and_cannot_be_read(written, tmp_path):
    written.close()
    written.close()
    assert not (tmp_path / "page-folder").exists()
    assert _reason(written.read) is FailureReason.TARGET_CHANGED


def test_a_page_cut_short_underneath_the_reader_is_refused_not_fatal(written):
    if sys.platform == "win32":
        with pytest.raises(OSError), open(written.environment[publisher.PAGE_VARIABLE], "r+b") as file:
            file.truncate(10)                           # Windows keeps a mapped file as long as it is
        assert written.read().fields == {"screen": "map"}
        return
    os.truncate(written.environment[publisher.PAGE_VARIABLE], 10)
    assert _reason(written.read, settle=0.02) is FailureReason.INCONSISTENT_SNAPSHOT


# --- writers that never pause ------------------------------------------------

def _check_while_written(page, process, stop):
    """Read what a writer publishes until it has shown enough, then its last state: each must agree with itself.

    The writer goes on until the file ``stop`` is there, so a slow reader meets it as often as a fast one.
    """
    revision, reads, seen, deadline = 0, 0, set(), time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            state = page.read(settle=5.0)
        except StatePageError as error:
            assert error.reason is FailureReason.UNSUPPORTED, error     # only before the first one
            assert process.poll() in (None, 0), "the writer failed"
            time.sleep(0.001)
            continue
        number = state.fields["number"]
        assert state.fields["twin"] == number == state.revision
        assert state.fields["filler"] == chr(97 + number % 26) * (number % 500)
        assert (state.schema, state.version) == ("writer", 3)
        assert state.revision >= revision
        revision, reads = state.revision, reads + 1
        seen.add(number)
        if state.fields["last"]:
            return
        if reads > 20 and len(seen) > 5:
            stop.touch()
    raise AssertionError("the writer's last state never showed")


def test_a_python_writer_is_read_whole_while_it_writes(page, tmp_path):
    stop = tmp_path / "stop"
    process = subprocess.Popen(  # nosec B603  # reason: this interpreter on a literal script
        [sys.executable, "-I", "-c", _PYTHON_WRITER, publisher.__file__, str(stop)])
    try:
        _check_while_written(page, process, stop)
        assert process.wait(30) == 0
    finally:
        process.kill()
        process.wait()


def _windows_compile(target: Path, work: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
    try:
        import build_frame_hook
    finally:
        sys.path.pop(0)
    if not build_frame_hook.VSWHERE.exists() or build_frame_hook._installation() is None:
        pytest.skip("no MSVC toolset here")
    arch = next(item for item in build_frame_hook.ARCHES if item.name == "x64")
    command = (f'cl /nologo /W4 /WX /O2 /I"{_HEADER_FOLDER}" "{_WRITER}" /Fo"{work.as_posix()}/" /Fe"{target}"')
    assert build_frame_hook._run(arch, [command]) == 0


@pytest.fixture(scope="module")
def native_writer(tmp_path_factory):
    """The C writer, built with warnings as errors, or a skip where there is no compiler."""
    work = tmp_path_factory.mktemp("state-writer")
    target = work / "state_writer.exe"
    if sys.platform == "win32":
        _windows_compile(target, work)
        return target
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if compiler is None:
        pytest.skip("no C compiler here")
    subprocess.run(  # nosec B603  # reason: a found compiler and this repository's own source
        [compiler, "-std=c99", "-D_DEFAULT_SOURCE", "-D_DARWIN_C_SOURCE", "-Wall", "-Wextra", "-Werror", "-O2",
         f"-I{_HEADER_FOLDER}", str(_WRITER), "-o", str(target)], check=True, timeout=60)
    return target


def test_a_native_writer_is_read_whole_while_it_writes(page, native_writer, tmp_path):
    stop = tmp_path / "stop"
    process = subprocess.Popen([str(native_writer), str(stop)])  # nosec B603  # reason: the writer built above
    try:
        _check_while_written(page, process, stop)
        assert process.wait(30) == 0
    finally:
        process.kill()
        process.wait()


def test_a_native_writer_without_a_page_does_nothing(native_writer, monkeypatch):
    monkeypatch.delenv(publisher.PAGE_VARIABLE, raising=False)
    monkeypatch.delenv(publisher.TOKEN_VARIABLE, raising=False)
    assert subprocess.run([str(native_writer)], check=False, timeout=30).returncode == 3  # nosec B603  # reason: as above


# --- the pages of one background desktop -------------------------------------

@pytest.fixture
def states(monkeypatch):
    running = {os.getpid()}
    kept = ProgramStates(lambda pid: pid in running)
    kept.running = running
    yield kept
    kept.close()


def _launched(states, pid, program=None, **fields):
    """A launch whose program (this process, or a forged number) publishes the given fields."""
    page = states.new_page()
    states.launched(pid, page)
    if fields:
        import json
        body = json.dumps(fields).encode("utf-8")
        header = publisher.HEADER.pack(publisher.MAGIC, page._token, b"s", 1, program or pid, 2, len(body), 0)
        _overwrite(page, 0, header[:publisher.CRC_AT]
                   + publisher.page_checksum(header, body).to_bytes(4, "little") + body)
    return page


def test_the_only_program_that_publishes_needs_no_name(states):
    states.running.update({1, 2})
    _launched(states, 1)
    _launched(states, 2, screen="map")
    assert states.read().fields == {"screen": "map"}
    assert states.read(2).fields == {"screen": "map"}
    assert _reason(states.read, 1) is FailureReason.UNSUPPORTED


def test_two_programs_that_publish_must_be_named_unless_one_has_ended(states):
    states.running.update({1, 2})
    _launched(states, 1, screen="one")
    _launched(states, 2, screen="two")
    with pytest.raises(BackgroundDesktopError, match="name one"):
        states.read()
    states.running.discard(1)
    assert states.read().fields == {"screen": "two"}


def test_a_state_counts_only_while_its_writer_runs(states):
    _launched(states, 1, screen="map")
    assert _reason(states.read) is FailureReason.TARGET_CHANGED
    started = time.monotonic()
    assert _reason(states.wait, {"screen": "list"}, timeout=5) is FailureReason.TARGET_CHANGED
    assert time.monotonic() - started < 2               # nothing can change it any more, so nothing is waited for


def test_a_started_program_may_publish_through_a_process_of_its_own(states):
    states.running.add(9)
    _launched(states, 1, program=9, screen="map")       # a launcher that has ended, as a venv's python may
    assert states.read(1).program == 9


def test_an_unknown_program_is_refused(states):
    with pytest.raises(BackgroundDesktopError, match="no program 5"):
        states.read(5)


def test_waiting_ends_once_the_fields_hold_the_values(states):
    states.running.add(1)
    page = _launched(states, 1, screen="list")
    del page

    def change():
        time.sleep(0.05)
        _launched(states, 1, screen="map", count=2)

    changer = threading.Thread(target=change)
    changer.start()
    assert states.wait({"screen": "map"}, timeout=5, poll=0.02).fields == {"screen": "map", "count": 2}
    changer.join()


def test_a_wait_that_runs_out_says_what_the_fields_hold(states):
    states.running.add(1)
    _launched(states, 1, screen="list", secret="unasked")
    with pytest.raises(BackgroundDesktopTimeout, match="'screen': 'list'") as caught:
        states.wait({"screen": "map"}, timeout=0.05)
    assert "unasked" not in str(caught.value)


def test_a_true_is_not_a_one(states):
    assert holds({"saved": True}, {"saved": True})
    assert not holds({"saved": 1}, {"saved": True})
    assert not holds({"saved": True}, {"saved": 1})
    assert not holds({}, {"saved": None})
