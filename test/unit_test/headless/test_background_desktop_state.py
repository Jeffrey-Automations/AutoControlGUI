"""``AC_background_desktop_state``: the command, the MCP tool, and a real program on a real background desktop.

The live program publishes with the one file a program would copy, answers a change of a
file it watches, and ends: what it said last is then no longer its state.
"""
import json
import os
import sys

import pytest

from je_auto_control.utils.background_desktop import commands, sessions
from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop, background_desktop_support
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.process_memory.located_probe import ProgramProbeError
from je_auto_control.utils.process_memory.models import FailureReason
from je_auto_control.utils.state_page import StatePageError, publisher
from je_auto_control.utils.state_page.page import PageState

_PROGRAM = """
import importlib.util, os, sys, time
spec = importlib.util.spec_from_file_location("publisher", sys.argv[1])
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)
step = 0
while True:
    step = max(step, len(os.listdir(sys.argv[2])))
    publisher.publish_state({"step": step, "ready": True, "pid": os.getpid()}, "live", 2)
    if step >= 2:
        break
    time.sleep(0.02)
time.sleep(0.5)
"""


class _Desktop:
    """Records what is asked of its programs' state."""

    mode, name, closed = "hidden", "fake", False

    def __init__(self, *_arguments) -> None:
        self.asked = []

    def state(self, expect, timeout, poll, program, probe):
        self.asked.append((expect, timeout, poll, program) if probe is None else (expect, probe.name, probe.fields))
        return PageState("editor", 2, 5, 42, {"screen": "map"})

    def processes(self):
        return []

    def close(self):
        self.closed = True
        return {"desktop": self.name, "closed": True, "launched": 0}


@pytest.fixture
def session(monkeypatch):
    monkeypatch.setattr(sessions, "BackgroundDesktop", _Desktop)
    sessions.close_all_background_desktops()
    yield sessions.open_background_desktop()["session"]
    sessions.close_all_background_desktops()


def _asked(session):
    return sessions._session(session).asked  # pylint: disable=protected-access  # reason: inspect the stand-in


def test_the_command_coerces_its_json_arguments_and_returns_plain_data(session):
    expected = {"schema": "editor", "version": 2, "revision": 5, "program": 42, "fields": {"screen": "map"}}
    assert commands.ac_state(session) == expected
    assert commands.ac_state(session, {"screen": "map"}, "3", "0.5", "42") == expected
    assert commands.ac_state(session, {}, program="") == expected
    assert commands.ac_state(session, "") == expected
    assert _asked(session) == [(None, 10.0, 0.1, None), ({"screen": "map"}, 3.0, 0.5, 42), ({}, 10.0, 0.1, None),
                               (None, 10.0, 0.1, None)]


def test_the_command_takes_a_probe_by_the_name_of_its_file_only(session, tmp_path, monkeypatch):
    described = {"program_probe": 1, "version": 1, "executable": {"name": "editor.exe", "sha256": "0" * 64},
                 "fields": {"screen": {"offset": 8, "type": "u32"}}}
    (tmp_path / "editor.json").write_text(json.dumps(described), encoding="utf-8")
    monkeypatch.setenv("JE_AUTOCONTROL_PROGRAM_PROBES", str(tmp_path))
    commands.ac_state(session, {"screen": 2}, probe="editor")
    commands.ac_state(session, probe="")
    assert _asked(session) == [({"screen": 2}, "editor", ("screen",)), (None, 10.0, 0.1, None)]
    for probe in (str(tmp_path / "editor.json"), described):
        with pytest.raises(ProgramProbeError, match="is not a program probe's name"):
            commands.ac_state(session, probe=probe)


def test_an_expectation_that_is_not_an_object_is_refused(session):
    with pytest.raises(BackgroundDesktopError, match="expect"):
        commands.ac_state(session, "screen=map")
    assert _asked(session) == []


def test_the_mcp_tool_only_reads(session):
    from je_auto_control.utils.mcp_server.tools import build_default_tool_registry
    tool = next(tool for tool in build_default_tool_registry(read_only=True, aliases=False)
                if tool.name == "ac_background_desktop_state")
    assert tool.annotations.read_only
    assert tool.handler(session=session, expect={"screen": "map"}, timeout=2)["fields"] == {"screen": "map"}
    assert _asked(session) == [({"screen": "map"}, 2.0, 0.1, None)]


@pytest.mark.skipif(not background_desktop_support()["available"], reason="needs background desktops")
def test_a_launched_programs_state_is_read_waited_for_and_ends_with_it(tmp_path):
    script, folder = tmp_path / "program.py", tmp_path / "steps"
    script.write_text(_PROGRAM, encoding="utf-8")
    folder.mkdir()
    with BackgroundDesktop() as desktop:
        started = desktop.launch([sys.executable, str(script), publisher.__file__, str(folder)])
        first = desktop.state({}, timeout=30)              # the first one, whatever it holds
        assert (first.schema, first.version, first.fields["step"]) == ("live", 2, 0)
        assert first.program == first.fields["pid"]
        with pytest.raises(BackgroundDesktopTimeout, match="'step': 0"):
            desktop.state({"step": 1}, timeout=0.1)
        (folder / "one").touch()
        second = desktop.state({"step": 1}, timeout=10, program=started["pid"])
        assert second.revision == first.revision + 1
        quiet = desktop.launch([sys.executable, "-c", "import time; time.sleep(30)"])
        with pytest.raises(StatePageError, match="published no state"):
            desktop.state(program=quiet["pid"])
        assert desktop.state().fields["step"] == 1      # the quiet one does not make it ambiguous
        path = desktop._states._pages[started["pid"]]._path  # pylint: disable=protected-access  # reason: see its end
        assert os.path.exists(path)
        (folder / "two").touch()
        desktop.state({"step": 2}, timeout=10)
        with pytest.raises(StatePageError) as ended:
            desktop.state({"step": 3}, timeout=10, program=started["pid"])
        assert ended.value.reason is FailureReason.TARGET_CHANGED
    assert not os.path.exists(os.path.dirname(path))
