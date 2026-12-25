"""Program probes: files that say where a program keeps a few fields, for programs that publish no state.

A probe is for one version of one program: it names the executable by its SHA-256, and each field by an
offset in that executable's image, pointers to follow from there, and a type. It is read, never searched
for: nothing here looks for values or takes an address. Whoever manages the computer puts the files into the
probe folder; commands choose one by name, so what they can read is what those files describe.
"""
from __future__ import annotations

import codecs
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from je_auto_control.utils.process_memory.models import (
    FailureReason, MemoryObservationError, ModuleSpan, ProcessIdentity, ReadPlan, ResolverView, ReviewedProbe, Scalar,
)

#: Names the folder probes are taken from by name.
FOLDER_VARIABLE = "JE_AUTOCONTROL_PROGRAM_PROBES"
PROBE_FORMAT = 1
MAX_FIELDS = 32
MAX_POINTERS = 8
MAX_TEXT_BYTES = 1024
_MAX_FILE_BYTES = 64 * 1024
_READ_S = 5.0
_IMAGE_MARK = b"MZ"
_INTEGERS = {f"{sign}{bits}": bits // 8 for sign in "iu" for bits in (8, 16, 32, 64)}
_TEXTS = {"utf8": "utf-8", "utf16": "utf-16-le"}
_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_NUMBER = re.compile(r"0[xX][0-9a-fA-F]{1,8}")


class ProgramProbeError(MemoryObservationError):
    """A probe that cannot be used, or fields it could not read, with why; no address or content is in the message."""

    def __init__(self, reason: FailureReason, detail: str) -> None:
        super().__init__(reason)
        self.args = (detail,)


@dataclass(frozen=True)
class FieldPlace:
    """Where a field is: ``offset`` in the executable's image; then each pointer read there, plus its step."""

    kind: str
    size: int
    offset: int = field(repr=False)
    pointers: tuple[int, ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class ProgramProbe:
    """The fields of one version of one program, as a probe file describes them."""

    name: str
    version: int
    executable: str
    sha256: str = field(repr=False)
    places: tuple[tuple[str, FieldPlace], ...] = field(repr=False)

    @property
    def fields(self) -> tuple[str, ...]:
        """The names of the fields."""
        return tuple(name for name, _place in self.places)

    def reviewed(self) -> ReviewedProbe:
        """The probe for one observation, with the most it may read."""
        reading = _Reading(self.places)
        steps = sum(len(place.pointers) for _name, place in self.places)
        reads = len(self.places) + steps + 1
        return ReviewedProbe(
            self.name, str(self.version), self.name, (self.sha256,), ("x86", "x64", "arm64"), self.fields,
            max_bytes=len(_IMAGE_MARK) + 8 * steps + sum(place.size for _name, place in self.places),
            max_regions=2 * reads,                      # a read may run over the edge of one region into the next
            timeout=_READ_S, max_value_bytes=4 * MAX_TEXT_BYTES, resolve=reading.resolve, decode=reading.decode)


@dataclass(frozen=True)
class ProbedState:
    """Fields read from a program's memory, one after the other while it ran: they may be of different moments.

    There is no revision, so nothing tells a finished change from one half made. Good for waiting and for
    choosing what to do next; no proof that something was done.
    """

    schema: str
    version: int
    program: int
    fields: Mapping[str, Scalar] = field(repr=False)

    def to_dict(self) -> dict[str, Any]:
        """The state as plain data, in the shape of a published one; ``revision`` is always ``None``."""
        return {"schema": self.schema, "version": self.version, "revision": None,
                "program": self.program, "fields": dict(self.fields)}


class _Reading:
    """One observation: the places found in it, and what the bytes read there mean."""

    def __init__(self, places: Sequence[tuple[str, FieldPlace]]) -> None:
        self._places = places
        self._present: list[tuple[str, FieldPlace]] = []

    def resolve(self, identity: ProcessIdentity, view: ResolverView) -> ReadPlan:
        """Follow every field's pointers now; a field behind a null pointer is absent."""
        module, width = view.main_module(), identity.pointer_bits // 8
        self._present, parts = [], []
        for name, place in self._places:
            address = _address(place, module, width, view)
            if address is not None:
                self._present.append((name, place))
                parts.append((address, place.size))
        return ReadPlan(module.base, len(_IMAGE_MARK), parts=tuple(parts))

    def decode(self, raw: bytes, _fields: tuple[str, ...]) -> Mapping[str, Scalar]:
        """The fields' values; ``None`` for an absent one."""
        if not raw.startswith(_IMAGE_MARK):
            raise MemoryObservationError(FailureReason.DECODE_FAILED)
        values: dict[str, Scalar] = {name: None for name, _place in self._places}
        start = len(_IMAGE_MARK)
        for name, place in self._present:
            values[name] = _value(place.kind, raw[start:start + place.size])
            start += place.size
        return values


def _address(place: FieldPlace, module: ModuleSpan, width: int, view: ResolverView) -> int | None:
    if place.offset + (width if place.pointers else place.size) > module.size:
        raise MemoryObservationError(FailureReason.UNREADABLE_REGION)
    address = module.base + place.offset
    for step in place.pointers:
        pointer = int.from_bytes(view.read(address, width), "little")
        if not pointer:
            return None
        address = pointer + step
    return address


def _value(kind: str, raw: bytes) -> Scalar:
    if kind == "bool":
        if raw not in (b"\0", b"\1"):
            raise MemoryObservationError(FailureReason.DECODE_FAILED)
        return raw == b"\1"
    if kind in _INTEGERS:
        return int.from_bytes(raw, "little", signed=kind.startswith("i"))
    # Up to the terminator, or the whole buffer; a character cut off at its end is left out.
    text = codecs.getincrementaldecoder(_TEXTS[kind])().decode(raw)
    return text.split("\0", 1)[0]


# --- probe files ---------------------------------------------------------------

def _refuse(detail: str) -> ProgramProbeError:
    return ProgramProbeError(FailureReason.UNSUPPORTED, detail)


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    names = [name for name, _value_ in pairs]
    if len(set(names)) != len(names):
        raise ValueError("a name is given twice")
    return dict(pairs)


def _object(value: Any, what: str, needed: set[str], optional: frozenset[str] = frozenset()) -> dict[str, Any]:
    if not isinstance(value, dict) or not needed <= set(value) <= needed | optional:
        raise _refuse(f"{what} holds {', '.join(sorted(needed | optional))}")
    return value


def _number(value: Any, what: str, lowest: int, highest: int) -> int:
    """A whole number; an offset may also be written as text in hexadecimal, which JSON has no numbers for."""
    if isinstance(value, str) and _NUMBER.fullmatch(value):
        value = int(value, 16)
    if type(value) is not int or not lowest <= value <= highest:
        raise _refuse(f"{what} is a whole number from {lowest} to {highest}")
    return value


def _kind(name: str, data: dict[str, Any]) -> tuple[str, int]:
    """What a field is and how many bytes it takes."""
    kind = data["type"]
    if not isinstance(kind, str) or not (kind == "bool" or kind in _INTEGERS or kind in _TEXTS):
        raise _refuse(f"the type of field {name!r} is one of {', '.join(('bool', *_INTEGERS, *_TEXTS))}")
    if (kind in _TEXTS) != ("size" in data):
        raise _refuse(f"field {name!r} needs a size exactly when it is text")
    if kind not in _TEXTS:
        return kind, _INTEGERS.get(kind, 1)
    size = _number(data["size"], f"the size of field {name!r}", 1, MAX_TEXT_BYTES)
    if kind == "utf16" and size % 2:
        raise _refuse(f"the size of field {name!r} is in bytes, two for each UTF-16 unit")
    return kind, size


def _place(name: str, value: Any) -> FieldPlace:
    data = _object(value, f"field {name!r}", {"offset", "type"}, frozenset({"pointers", "size"}))
    kind, size = _kind(name, data)
    steps = data.get("pointers", [])
    if not isinstance(steps, list) or len(steps) > MAX_POINTERS:
        raise _refuse(f"the pointers of field {name!r} are a list of at most {MAX_POINTERS} steps")
    return FieldPlace(kind, size, _number(data["offset"], f"the offset of field {name!r}", 0, 0xFFFFFFFF),
                      tuple(_number(step, f"a pointer step of field {name!r}", -0x80000000, 0x7FFFFFFF)
                            for step in steps))


def _executable(value: Any) -> tuple[str, str]:
    """The program a probe is for: its file name and its SHA-256."""
    program = _object(value, "executable", {"name", "sha256"})
    executable, digest = program["name"], program["sha256"]
    if not isinstance(executable, str) or not executable or re.search(r'[\\/:*?"<>|\0]', executable):
        raise _refuse("the executable's name is its file name, without a folder")
    digest = digest.lower() if isinstance(digest, str) else ""
    if not _SHA256.fullmatch(digest):
        raise _refuse("the executable's sha256 is 64 hexadecimal digits")
    return executable, digest


def parse_program_probe(name: str, value: Any) -> ProgramProbe:
    """The probe that parsed JSON describes; :class:`ProgramProbeError` says what is wrong with it."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise _refuse("a probe's name is 1-64 letters, digits, '-', '_' or '.', and starts with no '.'")
    data = _object(value, "a program probe", {"program_probe", "version", "executable", "fields"})
    if type(data["program_probe"]) is not int or data["program_probe"] != PROBE_FORMAT:
        raise _refuse(f"program_probe is {PROBE_FORMAT}, the format this version reads")
    executable, digest = _executable(data["executable"])
    fields = data["fields"]
    if not isinstance(fields, dict) or not 1 <= len(fields) <= MAX_FIELDS or not all(map(_NAME.fullmatch, fields)):
        raise _refuse(f"fields holds 1 to {MAX_FIELDS} fields, each named like a probe")
    return ProgramProbe(name, _number(data["version"], "version", 1, 0xFFFF), executable, digest,
                        tuple((key, _place(key, fields[key])) for key in fields))


def load_program_probe(path: str | os.PathLike[str]) -> ProgramProbe:
    """Read a probe file; the probe is named after it."""
    file = Path(os.path.realpath(os.fspath(path)))
    try:
        with file.open("rb") as source:
            raw = source.read(_MAX_FILE_BYTES + 1)
    except OSError as error:
        raise _refuse(f"program probe {file} cannot be read: {error.strerror}") from error
    if len(raw) > _MAX_FILE_BYTES:
        raise _refuse(f"program probe {file} is larger than {_MAX_FILE_BYTES} bytes")
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_once)
    except (ValueError, RecursionError) as error:
        raise _refuse(f"program probe {file} is not JSON: {error}") from error
    try:
        return parse_program_probe(file.stem, value)
    except ProgramProbeError as error:
        raise ProgramProbeError(error.reason, f"program probe {file}: {error}") from None


def probe_folder() -> Path:
    """Where probes chosen by name are: ``JE_AUTOCONTROL_PROGRAM_PROBES``, or a folder in the user's own."""
    chosen = os.environ.get(FOLDER_VARIABLE, "").strip()
    return Path(chosen).expanduser() if chosen else Path.home() / ".je_auto_control" / "program_probes"


def named_program_probe(name: str) -> ProgramProbe:
    """The probe ``name``.json of the probe folder; a name is never a path."""
    folder = probe_folder()
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise _refuse(f"{name!r} is not a program probe's name: it is the name of a file in {folder}, without .json")
    path = folder / f"{name}.json"
    if not path.is_file():
        there = ", ".join(sorted(entry.stem for entry in folder.glob("*.json"))) or "none"
        raise _refuse(f"there is no program probe {name!r} in {folder}; there: {there}")
    return load_program_probe(path)


__all__ = [
    "FOLDER_VARIABLE", "FieldPlace", "ProbedState", "ProgramProbe", "ProgramProbeError", "load_program_probe",
    "named_program_probe", "parse_program_probe", "probe_folder",
]
