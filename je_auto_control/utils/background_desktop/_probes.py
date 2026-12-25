"""What a program probe finds in the programs of a background desktop, for those that publish no state.

Read-only, and only programs the session launched or that they started: a virtual environment's
``python.exe`` and Chromium start another process that does the work. The process is asked for which
executable it runs, and that file's SHA-256 must be the one the probe is for; another version is refused,
not guessed at. A program launched with what pictures it from inside, or started by one, is refused too:
``launch(..., unmodified=True)`` leaves that out.
"""
from __future__ import annotations

import hashlib
import ntpath
import os
import threading
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from je_auto_control.utils.background_desktop import _members
from je_auto_control.utils.background_desktop._states import wait_for_fields
from je_auto_control.utils.background_desktop._wait import DEFAULT_WAIT_S
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.exception.cancellation import cancellation_checkpoint
from je_auto_control.utils.process_memory.located_probe import ProbedState, ProgramProbe, ProgramProbeError
from je_auto_control.utils.process_memory.models import (
    FailureReason, MemoryObservationError, Observation, ProcessIdentity,
)
from je_auto_control.utils.process_memory.reader import ProcessMemoryReader

_MAX_IMAGE_BYTES = 1 << 30
_ATTEST_S = 60.0
_CHUNK_BYTES = 1 << 20
_SAID = {
    FailureReason.ACCESS_DENIED: "Windows does not let this program be read",
    FailureReason.TARGET_CHANGED: "the program ended or changed while it was read",
    FailureReason.UNREADABLE_REGION: "a place the probe names cannot be read in the program as it is now",
    FailureReason.PARTIAL_READ: "a place the probe names cannot be read in the program as it is now",
    FailureReason.DECODE_FAILED: "a place the probe names does not hold a value of the field's type now",
    FailureReason.BUDGET_EXCEEDED: "the program's executable is too large to check, or the probe reads too much",
    FailureReason.DEADLINE_EXCEEDED: "reading the program's fields took too long",
    FailureReason.UNSUPPORTED: "the probe's places are not in this program",
}


class _Attested:
    """One process whose executable was found to be the probe's, and the reader of its memory."""

    def __init__(self, session: str, probe: ProgramProbe, observed: Any) -> None:
        from je_auto_control.utils.process_memory.windows import WindowsProcessProvider
        facts = observed.process
        self._facts = facts
        self.identity = ProcessIdentity("local", session, facts.pid, facts.birth, probe.name, probe.sha256,
                                        facts.architecture, facts.pointer_bits)
        self.reader = ProcessMemoryReader(WindowsProcessProvider(self._attest))

    def _attest(self, facts: Any) -> ProcessIdentity:
        """The identity, as long as the process measured is that one: its number and moment of birth say so."""
        if facts != self._facts:
            raise MemoryObservationError(FailureReason.TARGET_CHANGED)
        return self.identity


class ProgramProbes:
    """The probes read in one session."""

    def __init__(self, session: str, members: Callable[[], List[int]], modified: Callable[[int], bool]) -> None:
        """``members`` lists the session's processes; ``modified`` says whether one was not launched unmodified."""
        self._session, self._members, self._modified = session, members, modified
        self._attested: Dict[Tuple[int, str, str], _Attested] = {}
        self._digests: Dict[Tuple[str, int, int], str] = {}
        self._lock = threading.Lock()

    def using(self, probe: ProgramProbe) -> "_WithProbe":
        """The programs' state as ``probe`` finds it."""
        if not isinstance(probe, ProgramProbe):
            raise BackgroundDesktopError("probe is a ProgramProbe, as load_program_probe returns it")
        return _WithProbe(self, probe)

    # --- which process ----------------------------------------------------

    def _digest(self, path: str) -> str:
        """The SHA-256 of an executable, kept until the file changes."""
        facts = os.stat(path)
        key = (path, facts.st_size, facts.st_mtime_ns)
        if key not in self._digests:
            digest = hashlib.sha256()
            with open(path, "rb") as image:
                while chunk := image.read(_CHUNK_BYTES):
                    cancellation_checkpoint()
                    digest.update(chunk)
            self._digests[key] = digest.hexdigest()
        return self._digests[key]

    def _fitting(self, probe: ProgramProbe) -> List[int]:
        """The session's processes that run the very executable the probe is for."""
        fitting, seen = [], False
        for pid in self._members():
            path = _members.image_path(pid)
            if path is None or ntpath.basename(path).casefold() != probe.executable.casefold():
                continue
            seen = True
            try:
                if self._digest(path) == probe.sha256:
                    fitting.append(pid)
            except OSError:                             # gone or locked meanwhile: not one to read
                continue
        if fitting:
            return fitting
        if seen:
            raise ProgramProbeError(FailureReason.UNSUPPORTED, f"the {probe.executable} that runs here is another "
                                    f"version than probe {probe.name!r} is for: its SHA-256 differs")
        raise ProgramProbeError(FailureReason.TARGET_CHANGED,
                                f"no program here runs {probe.executable}, which probe {probe.name!r} is for")

    def _chosen(self, probe: ProgramProbe, program: Optional[int]) -> int:
        """The process to read: the only one that fits, or the one that is ``program`` or was started by it."""
        fitting = self._fitting(probe)
        if program is not None:
            fitting = [program] if program in fitting \
                else sorted(_members.started_by(program, self._members()) & set(fitting))
            if not fitting:
                raise ProgramProbeError(FailureReason.TARGET_CHANGED,
                                        f"program {program} runs no {probe.executable} here")
        if len(fitting) > 1:
            raise BackgroundDesktopError(f"several programs here run {probe.executable}; name one with program: "
                                         + ", ".join(map(str, fitting)))
        return fitting[0]

    def _attest(self, probe: ProgramProbe, pid: int) -> _Attested:
        """Ask the process itself, held open meanwhile, for its executable, and digest that."""
        from je_auto_control.utils.process_memory.windows_image import WindowsImageObserver
        self._refuse_modified(_members.line_of(pid))
        observer = WindowsImageObserver()
        try:
            observed = observer.observe(pid, max_bytes=_MAX_IMAGE_BYTES, timeout=_ATTEST_S,
                                        checkpoint=cancellation_checkpoint)
            if observed.sha256 != probe.sha256 or pid not in self._members():
                raise MemoryObservationError(FailureReason.TARGET_CHANGED)
        finally:
            observer.close()
        return _Attested(self._session, probe, observed)

    def _refuse_modified(self, pids: List[int]) -> None:
        if any(map(self._modified, pids)):
            raise ProgramProbeError(FailureReason.UNSUPPORTED, "this program, or the one that started it, was "
                                    "launched with what pictures it from inside; launch it with unmodified to read it")

    # --- reading ----------------------------------------------------------

    def read(self, probe: ProgramProbe, program: Optional[int] = None) -> ProbedState:
        """The probe's fields as they are now."""
        pid = self._chosen(probe, program)
        self._refuse_modified([pid])
        key = (pid, probe.sha256, probe.name)
        try:
            with self._lock:
                attested = self._attested.get(key)
                if attested is None:
                    attested = self._attested[key] = self._attest(probe, pid)
            found = attested.reader.observe(attested.identity, probe.reviewed(), probe.fields, target_id=self._session)
            if not isinstance(found, Observation):
                raise MemoryObservationError(found.reason)
        except ProgramProbeError:                       # says why already
            raise
        except MemoryObservationError as error:
            if error.reason is FailureReason.TARGET_CHANGED:
                self._forget(key)
            raise ProgramProbeError(error.reason, _SAID.get(error.reason, error.reason.value)) from error
        return ProbedState(probe.name, probe.version, pid, dict(found.fields))

    def any_runs(self) -> bool:
        """Whether a program of the session still runs."""
        return bool(self._members())

    def _forget(self, key: Tuple[int, str, str]) -> None:
        with self._lock:
            attested = self._attested.pop(key, None)
        if attested is not None:
            attested.reader.close_pending()

    def close(self) -> None:
        """Let go of every process read."""
        with self._lock:
            keys = list(self._attested)
        for key in keys:
            self._forget(key)


class _WithProbe:
    """Reads and waits as :class:`~._states.ProgramStates` does, for one probe."""

    def __init__(self, probes: ProgramProbes, probe: ProgramProbe) -> None:
        self._probes, self._probe = probes, probe

    def read(self, program: Optional[int] = None) -> ProbedState:
        """The fields as they are now."""
        return self._probes.read(self._probe, program)

    def wait(self, expect: Mapping[str, Any], program: Optional[int] = None, timeout: float = DEFAULT_WAIT_S,
             poll: float = 0.1) -> ProbedState:
        """The first read whose fields hold every expected value, type included."""
        unknown = sorted(set(expect) - set(self._probe.fields))
        if unknown:
            raise ProgramProbeError(FailureReason.SCOPE_DENIED,
                                    f"probe {self._probe.name!r} has no field {', '.join(map(repr, unknown))}")
        return wait_for_fields(lambda: self.read(program), self._probes.any_runs, expect, timeout, poll)
