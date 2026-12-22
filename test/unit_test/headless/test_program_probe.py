"""Program probes: the files, what they find in a program's memory, and which program a session reads."""
import hashlib
import json
import struct
import sys
import time
from pathlib import Path

import pytest

from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.process_memory import located_probe
from je_auto_control.utils.process_memory.located_probe import (
    ProbedState, ProgramProbeError, load_program_probe, named_program_probe, parse_program_probe,
)
from je_auto_control.utils.process_memory.models import (
    FailureReason, MemoryRegion, ModuleSpan, Observation, ProcessIdentity,
)
from je_auto_control.utils.process_memory.reader import ProcessMemoryReader

WINDOWS_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="program memory is read on Windows only")
SHA = "ab" * 32
BASE, HEAP = 0x140000000, 0x20000


def _described(fields=None, **changes):
    return {"program_probe": 1, "version": 3, "executable": {"name": "editor.exe", "sha256": SHA},
            "fields": {"number": {"offset": "0x100", "type": "u32"}} if fields is None else fields, **changes}


# --- the file ----------------------------------------------------------------

def test_a_probe_is_read_from_its_file_and_named_after_it(tmp_path, monkeypatch):
    (tmp_path / "editor.v3.json").write_text(json.dumps(_described()), encoding="utf-8")
    probe = load_program_probe(tmp_path / "editor.v3.json")
    assert (probe.name, probe.version, probe.executable, probe.sha256, probe.fields) == (
        "editor.v3", 3, "editor.exe", SHA, ("number",))
    assert probe.places[0][1].offset == 0x100
    monkeypatch.setenv(located_probe.FOLDER_VARIABLE, str(tmp_path))
    assert named_program_probe("editor.v3") == probe


def test_a_probe_is_chosen_by_name_and_never_by_path(tmp_path, monkeypatch):
    folder, outside = tmp_path / "probes", tmp_path / "outside.json"
    folder.mkdir()
    outside.write_text(json.dumps(_described()), encoding="utf-8")
    (folder / "known.json").write_text(json.dumps(_described()), encoding="utf-8")
    monkeypatch.setenv(located_probe.FOLDER_VARIABLE, str(folder))
    for name in ("../outside", str(outside), str(outside.with_suffix("")), "", ".", "..", "a/b", "C:known"):
        with pytest.raises(ProgramProbeError, match="is not a program probe's name"):
            named_program_probe(name)
    with pytest.raises(ProgramProbeError, match="there is no program probe 'outside' in .*; there: known"):
        named_program_probe("outside")


@pytest.mark.parametrize("changes, said", [
    ({"program_probe": 2}, "program_probe is 1"), ({"program_probe": True}, "program_probe is 1"),
    ({"extra": 1}, "a program probe holds"), ({"version": 0}, "version is a whole number"),
    ({"executable": {"name": "C:/x/editor.exe", "sha256": SHA}}, "without a folder"),
    ({"executable": {"name": "editor.exe", "sha256": "ab"}}, "64 hexadecimal digits"),
    ({"executable": {"name": "editor.exe"}}, "executable holds"),
    ({"fields": {}}, "1 to 32 fields"), ({"fields": {f"f{n}": {} for n in range(33)}}, "1 to 32 fields"),
    ({"fields": {"a b": {"offset": 0, "type": "u8"}}}, "1 to 32 fields"),
    ({"fields": {"a": {"offset": -1, "type": "u8"}}}, "offset of field 'a'"),
    ({"fields": {"a": {"offset": 1 << 32, "type": "u8"}}}, "offset of field 'a'"),
    ({"fields": {"a": {"offset": True, "type": "u8"}}}, "offset of field 'a'"),
    ({"fields": {"a": {"offset": "100", "type": "u8"}}}, "offset of field 'a'"),
    ({"fields": {"a": {"offset": 0, "type": "f32"}}}, "type of field 'a' is one of"),
    ({"fields": {"a": {"offset": 0, "type": "u8", "size": 4}}}, "exactly when it is text"),
    ({"fields": {"a": {"offset": 0, "type": "utf8"}}}, "exactly when it is text"),
    ({"fields": {"a": {"offset": 0, "type": "utf8", "size": 1025}}}, "size of field 'a'"),
    ({"fields": {"a": {"offset": 0, "type": "utf16", "size": 3}}}, "two for each"),
    ({"fields": {"a": {"offset": 0, "type": "u8", "pointers": [0] * 9}}}, "at most 8 steps"),
    ({"fields": {"a": {"offset": 0, "type": "u8", "pointers": [1 << 40]}}}, "pointer step of field 'a'"),
    ({"fields": {"a": {"offset": 0, "type": "u8", "address": 1}}}, "field 'a' holds"),
])
def test_a_description_that_says_too_much_too_little_or_nonsense_is_refused(changes, said):
    with pytest.raises(ProgramProbeError, match=said):
        parse_program_probe("editor", _described(**changes))


def test_a_file_that_is_not_one_probe_is_refused_with_its_name(tmp_path):
    for text, said in (("{", "is not JSON"), ('{"version": 1, "version": 2}', "given twice"), ("[]", "holds"),
                       (" " * 65537, "larger than")):
        path = tmp_path / "bad.json"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ProgramProbeError, match=said) as caught:
            load_program_probe(path)
        assert "bad.json" in str(caught.value)
    with pytest.raises(ProgramProbeError, match="cannot be read"):
        load_program_probe(tmp_path / "absent.json")


# --- what it finds -----------------------------------------------------------

class _Program:
    """A process with an executable's image and some heap, as the reader sees one."""

    def __init__(self, bits=64):
        self.bits, self.closed = bits, 0
        self.image, self.heap = bytearray(0x1000), bytearray(0x1000)
        self.image[:2] = b"MZ"
        self.who = ProcessIdentity("local", "s", 42, 900, "editor", SHA, "x64" if bits == 64 else "x86", bits)

    def open_readonly(self, _identity):
        return self

    def identity(self):
        return self.who

    def main_module(self):
        return ModuleSpan(self.base, len(self.image))

    @property
    def base(self):
        return BASE if self.bits == 64 else 0x400000

    def query_region(self, address):
        for base, data in ((self.base, self.image), (HEAP, self.heap)):
            if base <= address < base + len(data):
                return MemoryRegion(base, len(data), base, 4, True, True, False)
        return MemoryRegion(address & ~0xFFF, 0x1000, 0, 0, False, False, False)

    def read(self, address, size):
        base, data = (self.base, self.image) if address >= self.base else (HEAP, self.heap)
        return bytes(data[address - base:address - base + size])

    def close(self):
        self.closed += 1


def _found(program, fields):
    probe = parse_program_probe("editor", _described(fields))
    result = ProcessMemoryReader(program).observe(program.who, probe.reviewed(), probe.fields, target_id="s")
    assert program.closed == 1
    if isinstance(result, Observation):
        assert (result.consistency, result.revision) == ("best_effort", None)
        return dict(result.fields)
    return result.reason


@pytest.mark.parametrize("bits", [32, 64])
def test_fields_are_found_by_offset_and_through_pointers(bits):
    program, width = _Program(bits), bits // 8
    struct.pack_into("<IbB", program.image, 0x100, 70000, -3, 1)
    program.image[0x110:0x110 + width] = HEAP.to_bytes(width, "little")
    program.heap[0x20:0x20 + width] = (HEAP + 0x200).to_bytes(width, "little")
    program.heap[0x204:0x20A] = "Ann".encode("utf-16-le")
    program.heap[0x40:0x4B] = "早安 ok\0x".encode()
    assert _found(program, {
        "number": {"offset": 0x100, "type": "u32"}, "small": {"offset": "0x104", "type": "i8"},
        "saved": {"offset": 0x105, "type": "bool"},
        "title": {"offset": 0x110, "pointers": [0x40], "type": "utf8", "size": 12},
        "author": {"offset": 0x110, "pointers": [0x20, 4], "type": "utf16", "size": 32},
        "nobody": {"offset": 0x180, "pointers": [0x20, 4], "type": "utf16", "size": 32},
    }) == {"number": 70000, "small": -3, "saved": True, "title": "早安 ok", "author": "Ann", "nobody": None}


def test_text_that_fills_its_buffer_loses_only_a_character_cut_off_at_the_end():
    program = _Program()
    program.image[0x100:0x108] = "ab早安".encode()[:8].ljust(8, b"\0")
    assert _found(program, {"text": {"offset": 0x100, "type": "utf8", "size": 7}}) == {"text": "ab早"}


@pytest.mark.parametrize("fields, reason", [
    ({"a": {"offset": 0xFFE, "type": "u32"}}, FailureReason.UNSUPPORTED),                       # past the image
    ({"a": {"offset": 0xFFC, "pointers": [0], "type": "u8"}}, FailureReason.UNSUPPORTED),
    ({"a": {"offset": 0x200, "pointers": [0], "type": "u8"}}, FailureReason.UNREADABLE_REGION),  # a stray pointer
    ({"a": {"offset": 0x210, "type": "bool"}}, FailureReason.DECODE_FAILED),
    ({"a": {"offset": 0x210, "type": "utf8", "size": 4}}, FailureReason.DECODE_FAILED),
])
def test_places_that_hold_something_else_give_a_reason_and_no_value(fields, reason):
    program = _Program()
    program.image[0x200:0x208] = (0x7FFF00000000).to_bytes(8, "little")
    program.image[0x210:0x214] = b"\xff\xfe\xfd\xfc"
    assert _found(program, fields) is reason


def test_the_largest_probe_stays_inside_the_readers_limits():
    deepest = {"offset": 0, "pointers": [0] * 8, "type": "utf8", "size": 1024}
    reviewed = parse_program_probe("editor", _described({f"f{n}": deepest for n in range(32)})).reviewed()
    assert (reviewed.max_bytes, reviewed.max_regions) == (2 + 32 * (8 * 8 + 1024), 2 * (32 * 9 + 1))


def test_a_probed_state_looks_like_a_published_one_without_a_revision():
    assert ProbedState("editor", 3, 42, {"a": 1}).to_dict() == {
        "schema": "editor", "version": 3, "revision": None, "program": 42, "fields": {"a": 1}}


# --- which program -----------------------------------------------------------

@pytest.fixture
def running(monkeypatch, tmp_path):
    """A session's processes by number and executable, without Windows being asked for them."""
    from je_auto_control.utils.background_desktop import _members, _probes
    good, other = tmp_path / "good", tmp_path / "other"
    for folder, content in ((good, b"the one"), (other, b"another version")):
        folder.mkdir()
        (folder / "editor.exe").write_bytes(content)
    processes, parents, touched = {}, {}, set()
    monkeypatch.setattr(_members, "image_path", lambda pid: str(processes[pid]) if processes.get(pid) else None)
    monkeypatch.setattr(_members, "_parents", lambda: parents)
    probes = _probes.ProgramProbes("s", lambda: list(processes), touched.__contains__)
    probe = parse_program_probe("editor", _described(
        executable={"name": "Editor.EXE", "sha256": hashlib.sha256(b"the one").hexdigest()}))
    return {"probes": probes, "probe": probe, "processes": processes, "parents": parents, "touched": touched,
            "good": good / "editor.exe", "other": other / "editor.exe"}


@WINDOWS_ONLY
def test_the_process_that_does_the_work_is_found_behind_the_one_launched(running):
    running["processes"].update({10: running["other"], 11: running["good"], 12: None})
    running["parents"].update({11: 10})
    choose = running["probes"]._chosen  # pylint: disable=protected-access  # reason: the choice alone
    assert choose(running["probe"], None) == choose(running["probe"], 10) == choose(running["probe"], 11) == 11
    running["processes"][21] = running["good"]
    running["parents"].update({21: 20, 20: 13, 13: 1})
    with pytest.raises(BackgroundDesktopError, match="several programs here run Editor.EXE.*: 11, 21"):
        choose(running["probe"], None)
    assert choose(running["probe"], 10) == 11
    with pytest.raises(ProgramProbeError, match="program 13 runs no Editor.EXE here"):
        choose(running["probe"], 13)                        # 20, between them, is not the session's


@WINDOWS_ONLY
def test_another_version_no_program_and_a_program_with_a_library_loaded_are_refused(running):
    with pytest.raises(ProgramProbeError, match="no program here runs") as caught:
        running["probes"].read(running["probe"])
    assert caught.value.reason is FailureReason.TARGET_CHANGED
    running["processes"][10] = running["other"]
    with pytest.raises(ProgramProbeError, match="another version than probe 'editor' is for") as caught:
        running["probes"].read(running["probe"])
    assert caught.value.reason is FailureReason.UNSUPPORTED
    running["processes"][11] = running["good"]
    running["parents"].update({11: 12, 12: 13})                         # 12 and 13 have ended
    for touched in (11, 13):
        running["touched"].clear()
        running["touched"].add(touched)
        with pytest.raises(ProgramProbeError, match="launch it with unmodified"):
            running["probes"].read(running["probe"])


@WINDOWS_ONLY
def test_waiting_for_a_field_the_probe_lacks_is_refused_at_once_and_for_no_program_ends_at_once(running):
    using = running["probes"].using(running["probe"])
    started = time.monotonic()
    with pytest.raises(ProgramProbeError, match="has no field 'nope'"):
        using.wait({"nope": 1}, timeout=30)
    with pytest.raises(ProgramProbeError, match="no program here runs"):
        using.wait({"number": 1}, timeout=30)
    assert time.monotonic() - started < 5


@WINDOWS_ONLY
def test_a_program_launched_unmodified_gets_no_library_then_or_later(monkeypatch):
    from types import SimpleNamespace

    from je_auto_control.utils.background_desktop import _framehook
    from je_auto_control.utils.background_desktop.desktop import _launch_environment
    environment, layered = _launch_environment(0x8664, {"MARK": "1"}, True)
    assert not layered and environment is not None
    monkeypatch.setattr(_framehook, "available", lambda: True)
    monkeypatch.setattr(_framehook, "environment_allows", lambda: True)
    monkeypatch.setattr(_framehook, "_minimized", lambda _window: False)
    frames = _framehook.InsideFrames(lambda _pid: True)
    blank = SimpleNamespace(client_rect=(0, 0, 10, 10), blank=True)
    frames.created(41, False)
    frames.created(42, False)
    assert frames.worth_trying(7, 42, blank, True) and frames.worth_trying(7, 43, blank, True)
    frames.created(42, True)                                             # a number Windows gave out again
    assert frames.modified(41) and not frames.modified(42)
    assert frames.worth_trying(7, 41, blank, True)
    assert not any(frames.worth_trying(7, pid, blank, True) for pid in (42, 43))


# --- a real program ----------------------------------------------------------

#: Keeps its document where nobody but itself knows: a pointer in the executable's own data leads to it.
_SILENT = """
import ctypes, sys, tkinter
class Document(ctypes.Structure):
    _fields_ = [("number", ctypes.c_uint32), ("saved", ctypes.c_uint8), ("title", ctypes.c_char * 40),
                ("author", ctypes.c_void_p)]
kernel = ctypes.WinDLL("kernel32")
kernel.GetModuleHandleW.restype = ctypes.c_void_p
document, author = Document(7, 0, b"untitled", None), ctypes.create_unicode_buffer("Ann")
ctypes.c_void_p.from_address(kernel.GetModuleHandleW(None) + int(sys.argv[1])).value = ctypes.addressof(document)
root = tkinter.Tk()
root.title("Silent")
entry = tkinter.Entry(root)
entry.pack()
entry.focus_force()
def save(_event):
    document.title, document.author = entry.get().encode("utf-8"), ctypes.addressof(author)
    document.number += 1
    document.saved = 1
root.bind("<Return>", save)
root.mainloop()
"""


def _spare_data(image: bytes) -> int:
    """Where the executable's writable data ends on its last page: room nothing in the program uses."""
    header, = struct.unpack_from("<I", image, 0x3C)
    sections, = struct.unpack_from("<H", image, header + 6)
    optional, = struct.unpack_from("<H", image, header + 20)
    for number in range(sections):
        at = header + 24 + optional + 40 * number
        size, start = struct.unpack_from("<II", image, at + 8)
        writable = struct.unpack_from("<I", image, at + 36)[0] & 0x80000000
        if writable and -size % 4096 >= 24:
            return start + (size + 15) // 16 * 16
    pytest.skip("this Python's executable has no spare writable data")


@WINDOWS_ONLY
def test_a_program_that_publishes_nothing_is_driven_and_read_on_a_hidden_desktop(tmp_path):
    pytest.importorskip("tkinter")
    from je_auto_control.utils.background_desktop._members import line_of
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    program = Path(getattr(sys, "_base_executable", "") or sys.executable)     # behind a virtual environment's
    image = program.read_bytes()
    slot, script = _spare_data(image), tmp_path / "silent.py"
    script.write_text(_SILENT, encoding="utf-8")

    def field(kind, *steps, **size):
        return {"offset": slot, "pointers": list(steps), "type": kind, **size}

    executable = {"name": program.name, "sha256": hashlib.sha256(image).hexdigest()}
    probe = parse_program_probe("silent", _described({
        "number": field("u32", 0), "saved": field("bool", 4), "title": field("utf8", 5, size=40),
        "author": field("utf16", 48, 0, size=8)}, executable=executable))
    stale = parse_program_probe("silent", _described(executable={**executable, "sha256": SHA}))
    with BackgroundDesktop() as desktop:
        launched = desktop.launch([sys.executable, str(script), str(slot)], unmodified=True)
        desktop.wait_window("Silent", timeout=30)
        state = desktop.state({"title": "untitled"}, probe=probe, timeout=30)           # set before the window shows
        assert dict(state.fields) == {"number": 7, "saved": False, "title": "untitled", "author": None}
        assert state.program in {window["pid"] for window in desktop.windows()}
        desktop.type_text("Silent", "早安")
        desktop.press_key("Silent", "enter")
        saved = {"number": 8, "saved": True, "title": "早安", "author": "Ann"}
        state = desktop.state(saved, probe=probe, program=launched["pid"], timeout=30)  # all: one read may see half
        assert dict(state.fields) == saved
        with pytest.raises(ProgramProbeError, match="another version"):
            desktop.state(probe=stale)
        assert set(line_of(state.program)) >= {state.program, launched["pid"]}
