"""The reading side of a state page: made for one launched program, read while the program writes it.

The page is a file in a folder of the reader's own. On Windows it is read through a mapping, which the system
keeps in step with the program's and which no program can shorten underneath the reader; elsewhere it is read
as a file, which is in step with mappings there and cannot end the reader when the file is cut short.
"""
from __future__ import annotations

import hmac
import json
import mmap
import os
import secrets
import shutil
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Mapping, Optional

from je_auto_control.utils.process_memory.models import FailureReason, MemoryObservationError
from je_auto_control.utils.state_page.publisher import (
    HEADER, MAGIC, PAGE_VARIABLE, TOKEN_VARIABLE, check_fields, page_checksum,
)

DEFAULT_CAPACITY = 64 * 1024 - HEADER.size
MAX_CAPACITY = 1 << 20
#: How long a state that is being written is looked at again before the read is given up.
DEFAULT_SETTLE_S = 0.5
_TOKEN_BYTES = 32


class StatePageError(MemoryObservationError):
    """A state that could not be read, with why; nothing the program wrote is in the message."""

    def __init__(self, reason: FailureReason, detail: str) -> None:
        super().__init__(reason)
        self.args = (detail,)


@dataclass(frozen=True)
class PageState:
    """One whole state a program published. ``revision`` grows by one with every change."""

    schema: str
    version: int
    revision: int
    program: int
    fields: Mapping[str, Any] = field(repr=False)

    def to_dict(self) -> Dict[str, Any]:
        """The state as plain data."""
        return {"schema": self.schema, "version": self.version, "revision": self.revision,
                "program": self.program, "fields": dict(self.fields)}


class StatePage:
    """A page for one program to publish its state on, and the only reader of it."""

    def __init__(self, folder: str, capacity: int = DEFAULT_CAPACITY) -> None:
        """Make the page in ``folder``, which must exist, be the caller's alone and be deleted by :meth:`close`."""
        if type(capacity) is not int or not 0 < capacity <= MAX_CAPACITY:
            raise ValueError(f"a state page holds 1 to {MAX_CAPACITY} bytes of fields")
        self._folder, self._path = folder, os.path.join(folder, "page")
        self._token = secrets.token_bytes(_TOKEN_BYTES)
        self._capacity = capacity
        self._view: Optional[mmap.mmap] = None
        self._file: Any = None
        with open(self._path, "xb") as page:
            page.truncate(HEADER.size + capacity)
        self._file = open(self._path, "rb")  # pylint: disable=consider-using-with  # reason: held until close
        if sys.platform == "win32":
            self._view = mmap.mmap(self._file.fileno(), 0, access=mmap.ACCESS_READ)

    @property
    def environment(self) -> Dict[str, str]:
        """What the program's environment must hold for it to find the page."""
        return {PAGE_VARIABLE: self._path, TOKEN_VARIABLE: self._token.hex()}

    def _bytes(self, start: int, size: int) -> bytes:
        if self._file is None:
            raise StatePageError(FailureReason.TARGET_CHANGED, "the program's state page is closed")
        if self._view is not None:
            return self._view[start:start + size]
        return os.pread(self._file.fileno(), size, start)  # type: ignore[attr-defined,unused-ignore]  # reason: POSIX

    def _whole(self) -> Optional[tuple[tuple[Any, ...], bytes]]:
        """The header and the fields as one finished write left them, or None while there is no such thing."""
        header = self._bytes(0, HEADER.size)
        if len(header) != HEADER.size:
            return None
        parts = HEADER.unpack(header)
        sequence, length, checksum = parts[5:8]
        if sequence % 2 or length > self._capacity:
            return None
        body = self._bytes(HEADER.size, length)
        if len(body) != length or self._bytes(0, HEADER.size) != header or page_checksum(header, body) != checksum:
            return None
        return parts, body

    def read(self, settle: float = DEFAULT_SETTLE_S, pause: Callable[[float], None] = time.sleep) -> PageState:
        """The state published last; one being written is waited for up to ``settle`` seconds."""
        deadline = time.monotonic() + settle
        while True:
            if not any(self._bytes(0, HEADER.size)):
                raise StatePageError(FailureReason.UNSUPPORTED, "the program has published no state yet")
            whole = self._whole()
            if whole is not None:
                return self._checked(*whole)
            if time.monotonic() >= deadline:
                raise StatePageError(FailureReason.INCONSISTENT_SNAPSHOT,
                                     "the program's state page holds no finished state")
            pause(0.001)

    def _checked(self, parts: tuple[Any, ...], body: bytes) -> PageState:
        magic, token, schema, version, program, sequence = parts[:6]
        if magic != MAGIC:
            raise StatePageError(FailureReason.UNSUPPORTED, "the program's state page has an unknown format")
        if not hmac.compare_digest(token, self._token):
            raise StatePageError(FailureReason.TARGET_CHANGED, "the state was not written by the launched program")
        try:
            fields = check_fields(json.loads(body.decode("utf-8")))
            name = schema.rstrip(b"\x00").decode("ascii")
        except (ValueError, RecursionError) as error:
            raise StatePageError(FailureReason.DECODE_FAILED,
                                 "the program's state is not an object of plain fields") from error
        return PageState(schema=name, version=version, revision=sequence // 2, program=program, fields=fields)

    def close(self) -> None:
        """Let go of the page and delete it with its folder. Safe to call twice."""
        view, self._view = self._view, None
        if view is not None:
            view.close()
        page, self._file = self._file, None
        if page is not None:
            page.close()
            shutil.rmtree(self._folder, ignore_errors=True)


__all__ = ["DEFAULT_CAPACITY", "PageState", "StatePage", "StatePageError"]
