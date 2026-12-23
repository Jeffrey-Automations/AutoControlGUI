"""A program's control page: the host writes named commands, and the program reads only the ones it allowed.

A control spec is the program's word on which fields may be written and in what range; a value outside it, or
a field the spec does not name, is dropped when the page is read. The host may hold the same spec to refuse a
bad write at once. Nothing of the program's memory is touched: the two share a page, by consent.
"""
import os
import threading

import pytest

from je_auto_control.utils.background_desktop._program_controls import ProgramControls
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.process_memory.models import FailureReason
from je_auto_control.utils.state_page import (
    ControlCommand, ControlPage, ControlPageError, ControlSpec, ControlSubscriber, read_control,
)


@pytest.fixture
def paged(tmp_path, monkeypatch):
    """A control page the host writes and a subscriber the program reads, sharing one file through the env."""
    page = ControlPage(str(tmp_path), schema="my-editor-control", version=2)
    for name, value in page.environment.items():
        monkeypatch.setenv(name, value)
    subscriber = ControlSubscriber(ControlSpec({
        "speed": {"type": "int", "min": 0, "max": 10}, "paused": {"type": "bool"},
        "mode": {"type": "text", "choices": ["slow", "fast"]}, "label": {"type": "text", "max_length": 4}}))
    yield page, subscriber
    subscriber.close()
    page.close()


def test_a_control_spec_keeps_only_values_within_its_fields_and_ranges():
    spec = ControlSpec({"speed": {"type": "int", "min": 0, "max": 10}, "paused": {"type": "bool"},
                        "mode": {"type": "text", "choices": ["slow", "fast"]}, "label": {"type": "text",
                        "max_length": 4}})
    accepted, rejected = spec.check({"speed": 5, "paused": True, "mode": "fast", "label": "ok"})
    assert accepted == {"speed": 5, "paused": True, "mode": "fast", "label": "ok"} and not rejected
    accepted, rejected = spec.check({"speed": 50, "paused": 1, "mode": "zoom", "label": "toolong", "ghost": "x"})
    assert accepted == {}
    assert set(rejected) == {"speed", "paused", "mode", "label", "ghost"}
    assert "outside 0..10" in rejected["speed"] and rejected["ghost"] == "not a writable field"


def test_a_spec_refuses_an_unknown_type_or_key():
    with pytest.raises(ValueError, match="type"):
        ControlSpec({"x": {"type": "float"}})
    with pytest.raises(ValueError, match="unknown keys"):
        ControlSpec({"x": {"type": "int", "step": 2}})
    with pytest.raises(ValueError, match="1 to 64"):
        ControlSpec({})


@pytest.mark.parametrize("rule, said", [
    ({"type": "text", "max": 4}, "unknown keys"), ({"type": "int", "max_length": 4}, "unknown keys"),
    ({"type": "bool", "choices": [True]}, "unknown keys"), ({"type": "int", "min": "0"}, "whole numbers"),
    ({"type": "int", "max": True}, "whole numbers"), ({"type": "text", "max_length": 2.5}, "whole numbers"),
    ({"type": "int", "min": 3, "max": 2}, "min above its max"), ({"type": "int", "choices": []}, "as its choices"),
    ({"type": "int", "choices": ["1"]}, "as its choices"), ({"type": "text", "choices": "slow"}, "as its choices"),
    ({"type": ["int"]}, "needs a type"), ({}, "needs a type"), ("int", "needs a type"),
], ids=str)
def test_a_bound_that_nothing_would_hold_a_value_to_is_refused(rule, said):
    with pytest.raises(ValueError, match=said):
        ControlSpec({"x": rule})


def test_the_program_reads_the_command_the_host_wrote(paged):
    page, subscriber = paged
    assert subscriber.read() is None                 # nothing written yet
    page.write({"speed": 5, "mode": "fast", "paused": True})
    command = subscriber.read()
    assert isinstance(command, ControlCommand)
    assert command.schema == "my-editor-control" and command.version == 2 and command.revision == 1
    assert command.host == os.getpid()
    assert dict(command.fields) == {"speed": 5, "mode": "fast", "paused": True} and not command.rejected


def test_the_program_drops_what_its_spec_does_not_allow(paged):
    page, subscriber = paged
    page.write({"speed": 50, "mode": "slow", "ghost": "x", "label": "toolong"})
    command = subscriber.read()
    assert dict(command.fields) == {"mode": "slow"}
    assert set(command.rejected) == {"speed", "ghost", "label"}


def test_every_write_is_a_new_delivery_even_when_the_fields_are_the_same(paged):
    page, subscriber = paged
    page.write({"speed": 3})
    first = subscriber.read().revision
    page.write({"speed": 3})
    assert subscriber.read().revision == first + 1


def test_the_host_is_told_the_revision_the_program_reads(paged):
    page, subscriber = paged
    for expected in (1, 2, 3):
        assert page.write({"speed": 3})["revision"] == expected == subscriber.read().revision


def test_a_spec_holds_for_each_read_whatever_an_earlier_one_was_given(paged):
    page, _subscriber = paged
    page.write({"speed": 50, "mode": "slow"})
    assert dict(read_control().fields) == {"speed": 50, "mode": "slow"}
    kept = read_control(ControlSpec({"speed": {"type": "int", "max": 10}, "mode": {"type": "text"}}))
    assert dict(kept.fields) == {"mode": "slow"} and set(kept.rejected) == {"speed"}
    assert dict(read_control(ControlSpec({"speed": {"type": "int"}})).fields) == {"speed": 50}


def test_writers_at_once_lose_no_command_and_mix_none(paged):
    page, subscriber = paged
    told, start = [], threading.Barrier(4)

    def write(letter):
        start.wait(10)
        for _ in range(200):
            told.append(page.write({"mode": letter * 300, "label": letter})["revision"])

    writers = [threading.Thread(target=write, args=(letter,)) for letter in "abcd"]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join(30)
    assert sorted(told) == list(range(1, 801))
    subscriber.close()
    last = read_control()
    assert last.revision == 800 and last.fields["mode"] == last.fields["label"] * 300


def test_a_schema_and_version_can_be_stamped_per_command(paged):
    page, subscriber = paged
    page.write({"speed": 1}, schema="other", version=7)
    command = subscriber.read()
    assert command.schema == "other" and command.version == 7


def test_the_host_can_refuse_a_bad_write_up_front(paged):
    page, _subscriber = paged
    spec = ControlSpec({"speed": {"type": "int", "min": 0, "max": 10}})
    with pytest.raises(ControlPageError) as caught:
        page.write({"speed": 99}, spec=spec)
    assert caught.value.reason is FailureReason.UNSUPPORTED
    assert "speed" in caught.value.args[0]


@pytest.mark.parametrize("fields, stamp", [
    ({}, {}), ({"speed": 1.5}, {}), ({"speed": [1]}, {}), ({"a b": 1}, {}), ({"speed": 1 << 63}, {}),
    ({"label": "\ud800"}, {}), ("speed", {}), ({"speed": 1}, {"schema": "a b"}), ({"speed": 1}, {"version": -1}),
], ids=ascii)
def test_what_is_no_command_is_refused_in_the_frameworks_own_error_and_not_written(paged, fields, stamp):
    page, subscriber = paged
    page.write({"speed": 3})
    with pytest.raises(ControlPageError) as caught:
        page.write(fields, **stamp)
    assert caught.value.reason is FailureReason.UNSUPPORTED
    assert (subscriber.read().revision, dict(subscriber.read().fields)) == (1, {"speed": 3})


def test_a_closed_page_takes_no_command(tmp_path):
    page = ControlPage(str(tmp_path))
    page.close()
    page.close()
    with pytest.raises(ControlPageError, match="closed"):
        page.write({"speed": 1})


def test_a_command_too_large_for_the_page_is_refused(tmp_path):
    page = ControlPage(str(tmp_path), capacity=16)
    try:
        with pytest.raises(ControlPageError, match="the page holds"):
            page.write({"label": "x" * 64})
    finally:
        page.close()


def test_a_program_with_no_control_page_reads_nothing(monkeypatch):
    for name in ("AUTOCONTROL_CONTROL_PAGE", "AUTOCONTROL_CONTROL_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    subscriber = ControlSubscriber(ControlSpec({"speed": {"type": "int"}}))
    assert not subscriber.enabled
    assert subscriber.read() is None
    assert read_control() is None


def test_a_page_written_by_a_foreign_token_reads_as_nothing(tmp_path, monkeypatch):
    page = ControlPage(str(tmp_path))
    page.write({"speed": 1})
    monkeypatch.setenv("AUTOCONTROL_CONTROL_PAGE", page.environment["AUTOCONTROL_CONTROL_PAGE"])
    monkeypatch.setenv("AUTOCONTROL_CONTROL_TOKEN", "0" * 64)      # not the token the host wrote with
    subscriber = ControlSubscriber()
    try:
        assert subscriber.read() is None
    finally:
        subscriber.close()
        page.close()


def _page(tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    return ControlPage(str(folder))


def test_the_manager_writes_to_the_only_running_program(tmp_path):
    made = ProgramControls(lambda pid: pid in {41})
    made.launched(41, _page(tmp_path, "a"))
    try:
        result = made.write({"speed": 2})
        assert result["program"] == 41 and result["fields"] == {"speed": 2}
    finally:
        made.close()


def test_the_manager_needs_a_name_when_several_run(tmp_path):
    made = ProgramControls(lambda pid: pid in {41, 42})
    made.launched(41, _page(tmp_path, "a"))
    made.launched(42, _page(tmp_path, "b"))
    try:
        with pytest.raises(BackgroundDesktopError, match="name one with program"):
            made.write({"speed": 2})
        assert made.write({"speed": 2}, program=42)["program"] == 42
    finally:
        made.close()


def test_the_manager_refuses_when_none_runs(tmp_path):
    made = ProgramControls(lambda _pid: False)
    made.launched(41, _page(tmp_path, "a"))
    try:
        with pytest.raises(BackgroundDesktopError, match="no program is running"):
            made.write({"speed": 2})
    finally:
        made.close()


def test_the_command_and_facade_surfaces_are_wired():
    import je_auto_control as ac
    from je_auto_control.utils.executor.action_executor import executor
    assert "AC_background_desktop_control" in executor.known_commands()
    for name in ("background_control", "ControlPage", "ControlPageError", "ControlSpec", "ControlSubscriber",
                 "ControlCommand", "read_control"):
        assert name in ac.__all__
        getattr(ac, name)
