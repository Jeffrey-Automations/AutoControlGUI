"""The writing side of a control page: a host writes named commands for one launched program to read.

The page is a file in a folder of the host's own, mapped read-write. The host puts a small set of named fields
in it; the program that was launched reads them through :mod:`je_auto_control.utils.state_page.subscriber`,
keeps only the ones it allowed, and decides what to do. Nothing of the program's own memory is touched: the two
share a page, by consent. The format is the state page's (see :mod:`.publisher`) under the magic ``ACCTRL01``;
each :meth:`ControlPage.write` is one command delivery, so its revision grows whether or not the fields changed.
"""
from __future__ import annotations

import json
import mmap
import os
import secrets
import shutil
import threading
from typing import Any, Dict, Mapping, Optional

from je_auto_control.utils.process_memory.models import FailureReason, MemoryObservationError
from je_auto_control.utils.state_page.publisher import HEADER, check_fields, checked_schema, write_frame
from je_auto_control.utils.state_page.subscriber import (
    CONTROL_MAGIC, CONTROL_PAGE_VARIABLE, CONTROL_TOKEN_VARIABLE, ControlSpec,
)

DEFAULT_CAPACITY = 64 * 1024 - HEADER.size
MAX_CAPACITY = 1 << 20
_TOKEN_BYTES = 32


class ControlPageError(MemoryObservationError):
    """A command that could not be written, with why; nothing a program published is in the message."""

    def __init__(self, reason: FailureReason, detail: str) -> None:
        super().__init__(reason)
        self.args = (detail,)


class ControlPage:
    """A page for the host to write one program's commands on; the program is the only reader.

    The program finds the page through :attr:`environment`. It reads whatever is written last, so a command
    is one whole set of fields, not a stream of edits: write the fields you want in force together.
    """

    def __init__(self, folder: str, schema: str = "control", version: int = 1,
                 capacity: int = DEFAULT_CAPACITY) -> None:
        """Make the page in ``folder``, which must exist, be the caller's alone and be deleted by :meth:`close`."""
        if type(capacity) is not int or not 0 < capacity <= MAX_CAPACITY:
            raise ValueError(f"a control page holds 1 to {MAX_CAPACITY} bytes of fields")
        self._schema, self._version = checked_schema(schema, version)
        self._folder, self._path = folder, os.path.join(folder, "page")
        self._token = secrets.token_bytes(_TOKEN_BYTES)
        self._capacity = capacity
        self._lock = threading.Lock()
        self._view: Optional[mmap.mmap] = None
        self._file: Any = None
        with open(self._path, "xb") as page:
            page.truncate(HEADER.size + capacity)
        self._file = open(self._path, "r+b")  # pylint: disable=consider-using-with  # reason: held until close
        self._view = mmap.mmap(self._file.fileno(), 0)

    @property
    def environment(self) -> Dict[str, str]:
        """What the program's environment must hold for it to find the page."""
        return {CONTROL_PAGE_VARIABLE: self._path, CONTROL_TOKEN_VARIABLE: self._token.hex()}

    def write(self, fields: Mapping[str, Any], spec: Optional[ControlSpec] = None, schema: Optional[str] = None,
              version: Optional[int] = None) -> Dict[str, Any]:
        """Write a command: the fields in force, as plain values. Returns how it was written.

        ``fields`` are checked the way a state is (1-64 named text, whole-number, truth or null values). With
        ``spec`` the host rejects here anything the program would drop, so a mistake is caught at once rather
        than silently ignored; without one the program's own spec is the only guard. ``schema`` and ``version``,
        when given, stamp this command instead of the page's own. Every call is a new delivery; ``revision`` in
        what is returned is the number the program reads it under, so a program that publishes the last one it
        applied answers this very write. Nothing is written when :class:`ControlPageError` is raised.
        """
        try:
            stamp = checked_schema(self._schema.decode("ascii") if schema is None else schema,
                                   self._version if version is None else version)
            checked = check_fields(fields)
        except ValueError as error:
            raise ControlPageError(FailureReason.UNSUPPORTED, f"not a command: {error}") from error
        if spec is not None:
            accepted, rejected = spec.check(checked)
            if rejected:
                raise ControlPageError(FailureReason.UNSUPPORTED,
                                       f"the program does not allow { {name: why for name, why in rejected.items()} }")
            checked = accepted
        try:
            body = json.dumps(checked, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        except UnicodeEncodeError as error:
            raise ControlPageError(FailureReason.UNSUPPORTED, "the command holds text that is not Unicode") from error
        if len(body) > self._capacity:
            raise ControlPageError(FailureReason.UNSUPPORTED,
                                   f"the command is {len(body)} bytes; the page holds {self._capacity}")
        with self._lock:                                # two writers at once would mix their commands
            if self._view is None:
                raise ControlPageError(FailureReason.TARGET_CHANGED, "the program's control page is closed")
            revision = write_frame(self._view, CONTROL_MAGIC, self._token, stamp[0], stamp[1], os.getpid(), body)
        return {"schema": stamp[0].decode("ascii"), "version": stamp[1], "revision": revision, "fields": checked}

    def close(self) -> None:
        """Let go of the page and delete it with its folder. Safe to call twice."""
        with self._lock:
            view, self._view = self._view, None
            if view is not None:
                view.close()
        page, self._file = self._file, None
        if page is not None:
            page.close()
            shutil.rmtree(self._folder, ignore_errors=True)


__all__ = ["DEFAULT_CAPACITY", "ControlPage", "ControlPageError"]
