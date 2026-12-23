"""Publish a program's own state for whoever started it to read: a small shared page, standard library only.

A program started on a background desktop finds the page's path and a one-time token in its environment and
says how it is in a few named fields::

    from je_auto_control import publish_state
    publish_state({"screen": "editor", "saved": True}, schema="my-editor", version=1)

Started any other way there is no page: the call does nothing and returns ``False``, so it can stay in the
program. A program without this package copies this one file; ``ac_state_page.h`` beside it is for C and C++.

The page (little-endian): ``ACSTATE1``, the token (32 bytes), the schema's name (64, NUL padded), its version
and the writer's process number (4 each), a sequence (8), the length and the CRC-32 (4 each), then the fields
as a JSON object. The sequence is odd while a state is being written and even once it is whole. The CRC covers
the 124 bytes before it, with the finished sequence, and the fields: a reader never takes a half-written state
for a whole one, not even where another processor sees the writes in another order.
"""
import json
import mmap
import os
import re
import struct
import threading
import zlib
from typing import Any, Dict, Mapping, Optional, Tuple

PAGE_VARIABLE = "AUTOCONTROL_STATE_PAGE"
TOKEN_VARIABLE = "AUTOCONTROL_STATE_TOKEN"  # nosec B105  # reason: a variable's name, not a secret
MAGIC = b"ACSTATE1"
HEADER = struct.Struct("<8s32s64sIIQII")
#: Where the sequence, the length and the CRC lie in the header.
SEQUENCE_AT, LENGTH_AT, CRC_AT = 112, 120, 124
MAX_FIELDS = 64
_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_SCHEMA = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_TOKEN = re.compile(r"[0-9a-f]{64}")
_WORD = struct.Struct("<Q")
_HALVES = struct.Struct("<II")


def check_fields(fields: Any) -> Dict[str, Any]:
    """The fields as they may be published: at most 64 names, each with text, a whole number, a truth or None."""
    if not isinstance(fields, Mapping) or not 1 <= len(fields) <= MAX_FIELDS:
        raise ValueError(f"a state is 1 to {MAX_FIELDS} named fields")
    for name, value in fields.items():
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("a state field's name is 1-128 letters, digits, '_', '.', ':' or '-'")
        if isinstance(value, int) and not -(1 << 63) <= value < 1 << 63:
            raise ValueError(f"state field {name} does not fit 64 bits")
        if value is not None and not isinstance(value, (str, int)):
            raise ValueError(f"state field {name} is not text, a whole number, true, false or null")
    return dict(fields)


def checked_schema(schema: Any, version: Any) -> Tuple[bytes, int]:
    """A schema's name, as the page holds it, and its version."""
    if not isinstance(schema, str) or not _SCHEMA.fullmatch(schema):
        raise ValueError("a state schema's name is 1-64 letters, digits, '_', '.', ':' or '-'")
    if type(version) is not int or not 0 <= version < 1 << 32:
        raise ValueError("a state schema's version is a whole number from 0")
    return schema.encode("ascii"), version


def page_checksum(header: bytes, body: bytes) -> int:
    """The CRC-32 of a header (its own CRC left out) and the fields after it."""
    return zlib.crc32(body, zlib.crc32(header[:CRC_AT]))


def write_frame(view: "mmap.mmap", magic: bytes, token: bytes, schema: bytes, version: int, pid: int,
                body: bytes) -> int:
    """Write one whole state or command into the page: odd sequence, fields, header, then even sequence.

    A reader never takes a half-written frame for a whole one: the sequence is odd while ``body`` is going in
    and even once the header and CRC behind it are whole, even where another processor sees the writes reordered.
    The same format serves a program publishing its state and a host writing a program's control; the ``magic``
    tells them apart. Returns the finished frame's revision.
    """
    writing = _WORD.unpack(view[SEQUENCE_AT:LENGTH_AT])[0] | 1      # also past one a killed writer left open
    header = HEADER.pack(magic, token, schema, version, pid, writing + 1, len(body), 0)
    view[SEQUENCE_AT:LENGTH_AT] = _WORD.pack(writing)
    view[HEADER.size:HEADER.size + len(body)] = body
    view[:SEQUENCE_AT] = header[:SEQUENCE_AT]
    view[LENGTH_AT:HEADER.size] = _HALVES.pack(len(body), page_checksum(header, body))
    view[SEQUENCE_AT:LENGTH_AT] = _WORD.pack(writing + 1)
    return (writing + 1) // 2


class StatePublisher:
    """Writes one program's state to the page its environment names; does nothing where there is none.

    Give a program one publisher, or publish from one place: two that take turns overwrite each other's fields.
    """

    def __init__(self, schema: str = "program", version: int = 1) -> None:
        self._schema, self._version = checked_schema(schema, version)
        self._lock = threading.Lock()
        self._last: Optional[bytes] = None
        self._token = b""
        self._view: Optional[mmap.mmap] = self._opened()

    def _opened(self) -> Optional[mmap.mmap]:
        path, token = os.environ.get(PAGE_VARIABLE, ""), os.environ.get(TOKEN_VARIABLE, "")
        if not path or not _TOKEN.fullmatch(token):
            return None
        try:
            with open(path, "r+b") as page:
                view = mmap.mmap(page.fileno(), 0)
        except (OSError, ValueError):                   # the reader has gone, and its page with it
            return None
        if len(view) <= HEADER.size:
            view.close()
            return None
        self._token = bytes.fromhex(token)
        return view

    @property
    def enabled(self) -> bool:
        """Whether anybody can read what is published."""
        return self._view is not None

    def publish(self, fields: Mapping[str, Any]) -> bool:
        """Replace the published state with these fields; ``False`` when there is no page to write to.

        A state equal to the last one is not written again, so a new revision always means a change.
        """
        if self._view is None:
            return False
        body = json.dumps(check_fields(fields), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
        with self._lock:
            view = self._view
            if view is None:
                return False
            if len(body) > len(view) - HEADER.size:
                raise ValueError(f"the state is {len(body)} bytes; the page holds {len(view) - HEADER.size}")
            if body != self._last:
                self._write(view, body)
                self._last = body
        return True

    def _write(self, view: mmap.mmap, body: bytes) -> None:
        write_frame(view, MAGIC, self._token, self._schema, self._version, os.getpid(), body)

    def close(self) -> None:
        """Let go of the page; what was published last stays readable. Safe to call twice."""
        with self._lock:
            view, self._view = self._view, None
            if view is not None:
                view.close()


_shared: Dict[Tuple[str, int, str], StatePublisher] = {}
_shared_lock = threading.Lock()


def publish_state(fields: Mapping[str, Any], schema: str = "program", version: int = 1) -> bool:
    """Publish the program's state as :meth:`StatePublisher.publish` does, with one publisher per program."""
    key = (schema, version, os.environ.get(TOKEN_VARIABLE, ""))
    with _shared_lock:
        publisher = _shared.get(key)
        if publisher is None:
            publisher = _shared[key] = StatePublisher(schema, version)
    return publisher.publish(fields)


__all__ = ["PAGE_VARIABLE", "TOKEN_VARIABLE", "StatePublisher", "publish_state", "write_frame"]
