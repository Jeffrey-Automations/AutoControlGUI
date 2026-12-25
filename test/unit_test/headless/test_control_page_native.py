"""A C program under orders: ``ac_control_page.h`` reads what the host writes, and ``ac_state_page.h`` answers.

The program is built with warnings as errors, as C and as C++, and skipped where there is no compiler. Its
answers hold the revision of the command they are for, so the test knows which write each one belongs to.
"""
import json
import os
import subprocess  # nosec B404  # reason: starts the reader built from this repository's own source
import time
from pathlib import Path

import pytest

from je_auto_control.utils.background_desktop._states import wait_for_fields
from je_auto_control.utils.state_page import ControlPage, StatePage
from je_auto_control.utils.state_page.publisher import HEADER, SEQUENCE_AT
from headless._native_fixture import build_fixture

_READER = Path(__file__).resolve().parents[2] / "fixtures" / "state_page" / "control_reader.c"
_VARIABLES = ("AUTOCONTROL_CONTROL_PAGE", "AUTOCONTROL_CONTROL_TOKEN", "AUTOCONTROL_STATE_PAGE",
              "AUTOCONTROL_STATE_TOKEN")


@pytest.fixture(scope="module", params=["c", "c++"])
def reader(request, tmp_path_factory):
    return build_fixture(_READER, tmp_path_factory.mktemp("control-reader"), request.param)


class _Program:
    """The running reader, the page it is told on and the page it answers on."""

    def __init__(self, program, folder):
        (folder / "control").mkdir()
        (folder / "state").mkdir()
        self.control, self.state = ControlPage(str(folder / "control")), StatePage(str(folder / "state"))
        self.environment = {**self.control.environment, **self.state.environment}
        self.process = subprocess.Popen(  # nosec B603  # reason: the reader built above
            [str(program)], env={**_clean_environment(), **self.environment})

    def told(self, **fields):
        """Write a command; what the program says once it has applied that very one."""
        revision = self.control.write(fields)["revision"]
        return wait_for_fields(self.state.read, lambda: self.process.poll() is None, {"applied": revision}, 20,
                               0.01).fields

    def close(self):
        self.process.kill()
        self.process.wait()
        self.control.close()
        self.state.close()


def _clean_environment():
    return {name: value for name, value in os.environ.items() if name not in _VARIABLES}


@pytest.fixture
def program(reader, tmp_path):
    running = _Program(reader, tmp_path)
    yield running
    running.close()


def test_a_native_program_applies_a_command_and_says_which(program):
    said = program.told(speed=7, paused=True, label="map")
    assert (said["speed"], said["paused"], bytes.fromhex(said["label"])) == (7, 1, b"map")
    assert (said["schema"], said["version"]) == ("control", 1)
    assert said["host"] == os.getpid()
    again = program.told(speed=7, paused=False, label="map")
    assert again["applied"] == said["applied"] + 1 and again["paused"] == 0
    program.told(last=True)
    assert program.process.wait(20) == 0


@pytest.mark.parametrize("fields, kept", [
    ({"speed": 11}, {"speed": -1}), ({"speed": -1}, {"speed": -1}), ({"speed": "7"}, {"speed": -1}),
    ({"speed": True}, {"speed": -1}), ({"speed": None}, {"speed": -1}), ({"speed": 0}, {"speed": 0}),
    ({"paused": 1}, {"paused": -1}), ({"paused": "true"}, {"paused": -1}), ({"paused": False}, {"paused": 0}),
    ({"label": 5}, {"label": b""}), ({"label": "x" * 63}, {"label": b"x" * 63}), ({"label": "x" * 64}, {"label": b""}),
    ({"other": 3}, {"speed": -1, "paused": -1, "label": b""}),
], ids=str)
def test_a_native_program_keeps_only_what_it_allows(program, fields, kept):
    said = program.told(**fields)
    for name, value in kept.items():
        assert (bytes.fromhex(said[name]) if isinstance(value, bytes) else said[name]) == value


@pytest.mark.parametrize("label", [
    'say "hi"', "back\\slash\\", "tab\tline\nreturn\r\b\f", "\x01\x1f", "\u4e2d\u6587 \U0001f600", ',"speed":9}', "",
], ids=ascii)
def test_text_with_quotes_escapes_and_other_scripts_arrives_as_it_was_written(program, label):
    said = program.told(alabel=label, label=label, speed=3)
    assert bytes.fromhex(said["label"]).decode("utf-8") == label
    assert said["speed"] == 3                               # what is inside a text is never taken for a field


def test_text_that_would_end_early_in_c_is_not_taken(program):
    assert program.told(label="a\x00b")["label"] == ""


def test_a_native_program_never_takes_half_a_command(program):
    """The reader compares three fields of every command it takes, and ends with 4 where they disagree."""
    until, number = time.monotonic() + 1.5, 0
    while time.monotonic() < until:
        number += 1
        program.control.write({"number": number, "twin": number, "filler": chr(97 + number % 26) * (number % 500)})
        assert program.process.poll() is None, f"the reader ended with {program.process.poll()}"
    said = program.told(last=True)
    assert said["applied"] == number + 1
    assert program.process.wait(20) == 0


def test_a_page_the_host_did_not_write_reads_as_nothing(program):
    first = program.told(speed=1)["applied"]
    view = program.control._view                            # pylint: disable=protected-access  # reason: forges a page
    whole = bytes(view[:HEADER.size + 64])
    body = json.dumps({"speed": 2}).encode("ascii")
    for at, data in ((HEADER.size, body), (0, b"ACSTATE1"), (8, b"\x00" * 32), (SEQUENCE_AT, b"\x07")):
        view[at:at + len(data)] = data                      # fields without their checksum, format, token, unfinished
        time.sleep(0.05)
        state = program.state.read()
        assert (state.fields["applied"], state.fields["speed"]) == (first, 1), at
        view[:len(whole)] = whole
    assert program.told(speed=4)["speed"] == 4
    assert program.process.poll() is None


def test_a_native_program_without_a_page_reads_nothing(reader):
    ended = subprocess.run([str(reader)], env=_clean_environment(), check=False, timeout=30)  # nosec B603  # reason: as above
    assert ended.returncode == 3
