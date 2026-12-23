"""Read the commands whoever started this program writes for it: a small shared page, standard library only.

A program started on a background desktop finds a control page's path and a one-time token in its environment.
It opens a writable region for its host to put named commands in, says which fields may be written and in what
range, and reads only the ones that fit::

    from je_auto_control import ControlSubscriber, ControlSpec
    control = ControlSubscriber(ControlSpec({"speed": {"type": "int", "min": 0, "max": 10},
                                             "paused": {"type": "bool"}}))
    command = control.read()           # None until the host writes, then the latest whole command
    if command is not None and command.revision != applied:
        apply(command.fields)          # only fields the spec allows are here; the program is the final word
        applied = command.revision

Started any other way there is no page: :meth:`ControlSubscriber.read` returns ``None`` for ever, so the loop
can stay in the program. A program without this package copies this one file. The host never changes the
program's memory: it writes to this page, and the program decides what, if anything, to do. The page's format
is the state page's (see :mod:`je_auto_control.utils.state_page.publisher`) under the magic ``ACCTRL01``.
"""
import json
import mmap
import os
import re
import struct
import time
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

CONTROL_PAGE_VARIABLE = "AUTOCONTROL_CONTROL_PAGE"
CONTROL_TOKEN_VARIABLE = "AUTOCONTROL_CONTROL_TOKEN"  # nosec B105  # reason: a variable's name, not a secret
CONTROL_MAGIC = b"ACCTRL01"
_HEADER = struct.Struct("<8s32s64sIIQII")
_SEQUENCE_AT, _LENGTH_AT, _CRC_AT = 112, 120, 124
MAX_FIELDS = 64
_FIELD_TYPES = ("text", "int", "bool")
_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_TOKEN = re.compile(r"[0-9a-f]{64}")
#: How long a command still being written is looked at again before this read gives up for now.
DEFAULT_SETTLE_S = 0.1


class ControlSpec:
    """Which fields a program lets its host write, and the type and range each must keep.

    Each field is ``{"type": "text" | "int" | "bool"}`` with optional bounds: ``min`` and ``max`` for an int,
    ``max_length`` for text, and ``choices`` (a list of allowed values) for either. A field the spec does not
    name, or one outside its type or bounds, is dropped when the page is read, so the program only ever sees
    values it agreed to.
    """

    def __init__(self, fields: Mapping[str, Mapping[str, Any]]) -> None:
        if not isinstance(fields, Mapping) or not 1 <= len(fields) <= MAX_FIELDS:
            raise ValueError(f"a control spec is 1 to {MAX_FIELDS} named fields")
        self._fields = {name: self._checked_rule(name, rule) for name, rule in fields.items()}

    @staticmethod
    def _checked_rule(name: str, rule: Mapping[str, Any]) -> Dict[str, Any]:
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("a control field's name is 1-128 letters, digits, '_', '.', ':' or '-'")
        if not isinstance(rule, Mapping) or rule.get("type") not in _FIELD_TYPES:
            raise ValueError(f"control field {name} needs a type of {', '.join(_FIELD_TYPES)}")
        allowed = {"type", "min", "max", "max_length", "choices"}
        if set(rule) - allowed:
            raise ValueError(f"control field {name} has unknown keys {sorted(set(rule) - allowed)}")
        return dict(rule)

    @property
    def fields(self) -> Dict[str, Dict[str, Any]]:
        """The spec as plain data, one rule per field name."""
        return {name: dict(rule) for name, rule in self._fields.items()}

    def check(self, fields: Mapping[str, Any]) -> Tuple[Dict[str, Any], Dict[str, str]]:
        """Split a host's fields into those this spec allows and those it rejects, with a reason for each."""
        accepted: Dict[str, Any] = {}
        rejected: Dict[str, str] = {}
        for name, value in fields.items():
            rule = self._fields.get(name)
            if rule is None:
                rejected[name] = "not a writable field"
                continue
            trouble = _field_trouble(rule, value)
            if trouble:
                rejected[name] = trouble
            else:
                accepted[name] = value
        return accepted, rejected


def _type_trouble(kind: str, value: Any) -> str:
    """Why a value is the wrong type for a field of ``kind``, or '' when it is right (``True`` is not an int)."""
    if kind == "bool" and type(value) is not bool:
        return "not true or false"
    if kind == "int" and type(value) is not int:
        return "not a whole number"
    if kind == "text" and not isinstance(value, str):
        return "not text"
    return ""


def _bound_trouble(rule: Mapping[str, Any], value: Any) -> str:
    """Why a right-typed value falls outside a field's bounds, or '' when it is within them."""
    if rule["type"] == "int" and (("min" in rule and value < rule["min"]) or ("max" in rule and value > rule["max"])):
        return f"outside {rule.get('min', '-')}..{rule.get('max', '-')}"
    if rule["type"] == "text" and "max_length" in rule and len(value) > rule["max_length"]:
        return f"longer than {rule['max_length']}"
    return ""


def _field_trouble(rule: Mapping[str, Any], value: Any) -> str:
    """Why a value does not fit a spec field, or '' when it does."""
    if "choices" in rule and value not in rule["choices"]:
        return _type_trouble(rule["type"], value) or f"not one of {rule['choices']}"
    return _type_trouble(rule["type"], value) or _bound_trouble(rule, value)


@dataclass(frozen=True)
class ControlCommand:
    """One whole set of commands the host wrote. ``revision`` grows by one with every change."""

    schema: str
    version: int
    revision: int
    host: int
    fields: Mapping[str, Any] = field(repr=False)
    rejected: Mapping[str, str] = field(default_factory=dict, repr=False)


class ControlSubscriber:
    """Reads the control page its environment names; :meth:`read` returns ``None`` where there is none.

    Give a program one subscriber, or read from one place. ``spec``, when given, drops every field the program
    did not allow, so the caller only ever sees values within the contract it declared.
    """

    def __init__(self, spec: Optional[ControlSpec] = None) -> None:
        self._spec = spec
        self._token = b""
        self._file: Any = None
        self._view: Optional[mmap.mmap] = None
        self._open()

    def _open(self) -> None:
        path, token = os.environ.get(CONTROL_PAGE_VARIABLE, ""), os.environ.get(CONTROL_TOKEN_VARIABLE, "")
        if not path or not _TOKEN.fullmatch(token):
            return
        try:
            self._file = open(path, "rb")  # pylint: disable=consider-using-with  # reason: held until close
            if os.name == "nt":
                self._view = mmap.mmap(self._file.fileno(), 0, access=mmap.ACCESS_READ)
        except (OSError, ValueError):               # the host has gone, and its page with it
            self.close()
            return
        self._token = bytes.fromhex(token)

    @property
    def enabled(self) -> bool:
        """Whether a host can write commands for this program to read."""
        return self._file is not None

    def _bytes(self, start: int, size: int) -> bytes:
        if self._view is not None:
            return self._view[start:start + size]
        return os.pread(self._file.fileno(), size, start)  # type: ignore[attr-defined,unused-ignore]  # reason: POSIX

    def read(self, settle: float = DEFAULT_SETTLE_S, pause: Callable[[float], None] = time.sleep) -> Optional[
            ControlCommand]:
        """The command set written last, or ``None`` where there is no page or nothing whole to read yet.

        A set being written is looked at again for up to ``settle`` seconds; a foreign or corrupt page reads
        as ``None``, so a program never acts on what its host did not write.
        """
        if self._file is None:
            return None
        deadline = time.monotonic() + max(0.0, settle)
        while True:
            whole = self._whole()
            if whole is not None:
                return self._command(*whole)
            if time.monotonic() >= deadline:
                return None
            pause(0.001)

    def _whole(self) -> Optional[Tuple[Tuple[Any, ...], bytes]]:
        header = self._bytes(0, _HEADER.size)
        if len(header) != _HEADER.size or not any(header):
            return None
        parts = _HEADER.unpack(header)
        sequence, length, checksum = parts[5:8]
        if sequence % 2 or length > self._capacity():
            return None
        body = self._bytes(_HEADER.size, length)
        crc = zlib.crc32(body, zlib.crc32(header[:_CRC_AT]))
        if len(body) != length or self._bytes(0, _HEADER.size) != header or crc != checksum:
            return None
        return parts, body

    def _capacity(self) -> int:
        if self._view is not None:
            return len(self._view) - _HEADER.size
        return max(0, os.fstat(self._file.fileno()).st_size - _HEADER.size)

    def _command(self, parts: Tuple[Any, ...], body: bytes) -> Optional[ControlCommand]:
        magic, token, schema, version, host, sequence = parts[:6]
        if magic != CONTROL_MAGIC or token != self._token:
            return None
        try:
            fields = json.loads(body.decode("utf-8"))
            name = schema.rstrip(b"\x00").decode("ascii")
        except (ValueError, RecursionError):
            return None
        if not isinstance(fields, dict):
            return None
        rejected: Dict[str, str] = {}
        if self._spec is not None:
            fields, rejected = self._spec.check(fields)
        return ControlCommand(schema=name, version=version, revision=sequence // 2, host=host,
                              fields=fields, rejected=rejected)

    def close(self) -> None:
        """Let go of the page; the host still owns and deletes it. Safe to call twice."""
        view, self._view = self._view, None
        if view is not None:
            view.close()
        page, self._file = self._file, None
        if page is not None:
            page.close()


_shared: Dict[Tuple[str, ...], ControlSubscriber] = {}


def read_control(spec: Optional[ControlSpec] = None) -> Optional[ControlCommand]:
    """Read the latest command with one shared subscriber; ``None`` where no host writes for this program."""
    key = (os.environ.get(CONTROL_PAGE_VARIABLE, ""), os.environ.get(CONTROL_TOKEN_VARIABLE, ""))
    subscriber = _shared.get(key)
    if subscriber is None:
        subscriber = _shared[key] = ControlSubscriber(spec)
    return subscriber.read()


__all__ = ["CONTROL_MAGIC", "CONTROL_PAGE_VARIABLE", "CONTROL_TOKEN_VARIABLE", "ControlCommand", "ControlSpec",
           "ControlSubscriber", "read_control"]
