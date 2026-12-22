"""Run one action list for every row of a data list, each row on a background desktop of its own, a few at a time.

The actions read ``${row.column}`` for the row's data and pass ``${session}`` to the ``AC_background_desktop_*``
commands. Each row starts from the variables the caller had and keeps its own; its desktop is closed after it, with
everything launched there, whether it passed or not. One row that fails holds no other up::

    run_background_batch(
        actions=[["AC_background_desktop_launch", {"session": "${session}", "argv": ["notepad.exe"]}],
                 ["AC_background_desktop_wait", {"session": "${session}", "window": "Notepad"}],
                 ["AC_background_desktop_type", {"session": "${session}", "text": "${row.name}"}]],
        rows="people.csv", max_parallel=4, record_path="people.jsonl")

``record_path`` keeps, as JSON lines, when each row started and how it ended. With ``only_failed`` the rows it says
passed are not run again, only the others: those that failed, those the batch never came to, and those that were
running when it was stopped (what such a row had done by then is not known). The record holds no row's data, only a
digest that shows whether the row is still the one it was.
"""
import hashlib
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from je_auto_control.utils.background_desktop import sessions
from je_auto_control.utils.background_desktop._slots import machine_limit
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopBusy, BackgroundDesktopError
from je_auto_control.utils.exception.cancellation import cancellation_checkpoint
from je_auto_control.utils.exception.control_signals import raise_if_run_interrupted
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.executor.run_control import (
    ExecutionStopped, bound_stop_token, checkpoint, current_stop_token, pause, shield_depth,
)
from je_auto_control.utils.json_store.json_store import append_json_line
from je_auto_control.utils.logging.logging_instance import autocontrol_logger
from je_auto_control.utils.logging.secret_scope import scrub_secret_text
from je_auto_control.utils.rbac.deferred import DeferredAuthorization

#: The most rows one batch takes.
MAX_ROWS = 10_000
#: How long a row waits for a place while others hold as many background desktops as may be open.
PLACE_WAIT_S = 600.0
_PLACE_POLL_S = 0.25
_RECORD_VERSION = 1
# The executor's own containment set: what one row may fail with without ending the batch.
_ROW_ERRORS = (AutoControlException, OSError, RuntimeError, ArithmeticError, AttributeError, TypeError, ValueError,
               LookupError)

Actions = Union[Sequence[Any], Mapping[str, Any], str, "os.PathLike[str]"]
Rows = Union[Sequence[Mapping[str, Any]], Mapping[str, Any], str, "os.PathLike[str]"]


@dataclass(frozen=True)
class BackgroundBatchRow:
    """How one row ended. ``earlier`` is true when it passed in the run the record is from and was not run now."""

    row: int
    passed: bool
    seconds: float = 0.0
    error: Optional[str] = None
    earlier: bool = False
    #: Why the row's desktop could not be closed; it is still listed then.
    left_open: Optional[str] = None


@dataclass
class BackgroundBatchReport:
    """Every row's outcome, in the order of the data."""

    results: List[BackgroundBatchRow] = field(default_factory=list)
    seconds: float = 0.0
    record_path: Optional[str] = None

    @property
    def failures(self) -> List[BackgroundBatchRow]:
        """The rows that did not pass."""
        return [entry for entry in self.results if not entry.passed]

    @property
    def success(self) -> bool:
        """Whether there were rows and every one passed."""
        return bool(self.results) and not self.failures

    def to_dict(self) -> Dict[str, Any]:
        """The report as JSON-friendly values."""
        failed = len(self.failures)
        return {"total": len(self.results), "passed": len(self.results) - failed, "failed": failed,
                "earlier": sum(entry.earlier for entry in self.results), "success": self.success,
                "seconds": self.seconds, "record_path": self.record_path,
                "results": [asdict(entry) for entry in self.results]}


def _digest(row: Mapping[str, Any]) -> str:
    text = json.dumps(row, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class _Record:
    """The JSON lines a batch leaves: a heading, then for each row when it started and how it ended."""

    def __init__(self, path: Optional[Union[str, "os.PathLike[str]"]], rows: List[Dict[str, Any]],
                 go_on: bool) -> None:
        self.path = Path(os.path.realpath(os.path.expanduser(os.fspath(path)))) if path else None
        self._digests = [_digest(row) for row in rows]
        self._lock = threading.Lock()
        self.passed: Dict[int, float] = {}
        if go_on:
            self.passed = self._read()
        elif self.path is not None:
            self._begin(self.path)

    def _begin(self, path: Path) -> None:
        if path.exists():
            raise BackgroundDesktopError(f"{path} is there already: set only_failed to go on with the batch it is "
                                         "from, or name another file")
        if not path.parent.is_dir():
            raise BackgroundDesktopError(f"directory does not exist: {path.parent}")
        self._write({"background_batch": _RECORD_VERSION, "rows": len(self._digests)})

    def _read(self) -> Dict[int, float]:
        """The rows the record says passed, with their seconds."""
        if self.path is None:
            raise BackgroundDesktopError("only_failed needs the record_path of the batch to go on with")
        if not self.path.is_file():
            raise BackgroundDesktopError(f"no batch to go on with: {self.path} is not there")
        lines = [_json_object(line) for line in self.path.read_text(encoding="utf-8").splitlines()]
        self._check_heading(lines[0] if lines else {})
        return {entry["row"]: float(entry.get("seconds") or 0.0) for entry in lines[1:]
                if entry.get("passed") is True and self._same_row(entry)}

    def _check_heading(self, heading: Dict[str, Any]) -> None:
        if heading.get("background_batch") != _RECORD_VERSION:
            raise BackgroundDesktopError(f"{self.path} is not a background batch's record")
        if heading.get("rows") != len(self._digests):
            raise BackgroundDesktopError(f"{self.path} is of a batch of {heading.get('rows')} rows; "
                                         f"the data has {len(self._digests)} now")

    def _same_row(self, entry: Dict[str, Any]) -> bool:
        number = entry.get("row")
        if not isinstance(number, int) or not 0 <= number < len(self._digests) \
                or entry.get("digest") != self._digests[number]:
            raise BackgroundDesktopError(f"row {number} is not the one {self.path} is about: the data changed")
        return True

    def started(self, number: int) -> None:
        """Note that a row is about to run, before anything of it does."""
        self._write({"row": number, "digest": self._digests[number], "started": _now()})

    def ended(self, outcome: BackgroundBatchRow) -> None:
        """Note how a row ended."""
        self._write({"row": outcome.row, "digest": self._digests[outcome.row], "ended": _now(),
                     "passed": outcome.passed, "seconds": outcome.seconds, "error": outcome.error})

    def _write(self, entry: Dict[str, Any]) -> None:
        if self.path is not None:
            with self._lock:
                append_json_line(self.path, json.dumps(entry, ensure_ascii=False))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json_object(line: str) -> Dict[str, Any]:
    """One line of a record; a line cut off while it was written says nothing."""
    try:
        value = json.loads(line)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


class _Batch:
    """What every row's worker shares: the actions, and the caller's commands, variables, identity and stop."""

    def __init__(self, actions: List[Any], rows: List[Dict[str, Any]], mode: str, record: _Record) -> None:
        from je_auto_control.utils.executor.action_executor import _running_executor
        caller = _running_executor()
        self._actions, self._rows, self._mode, self._record = actions, rows, mode, record
        # Taken here: a pool thread sees none of it unless it is handed over.
        self._commands, self._macros = dict(caller.event_dict), dict(caller.macros)
        self._variables = caller.variables.as_dict()
        self._authority = DeferredAuthorization.capture()
        self._token, self._shield = current_stop_token(), shield_depth()

    def run_row(self, number: int) -> BackgroundBatchRow:
        """Run one row on a pool thread, as part of the caller's run; a stop is raised, a failure returned."""
        with bound_stop_token(self._token, self._shield):
            cancellation_checkpoint()
            checkpoint()
            # A pool thread starts outside the caller's scopes: without its identity a privileged command ran unchecked.
            with self._authority.context_scope():
                outcome = self._run_on_own_desktop(number)
            self._record.ended(outcome)
            return outcome

    def _run_on_own_desktop(self, number: int) -> BackgroundBatchRow:
        started, error, left_open = time.monotonic(), None, None
        try:
            session = _open_when_there_is_room(self._mode)
            started = time.monotonic()                      # the wait for a place is not the row's time
            try:
                self._record.started(number)
                self._executor(number, session).execute_action(self._actions, raise_on_error=True)
            finally:
                left_open = _close(session)
        except ExecutionStopped:
            raise                                           # the caller's run was stopped: not this row's outcome
        except _ROW_ERRORS as failure:
            raise_if_run_interrupted(failure)
            error = scrub_secret_text(f"{type(failure).__name__}: {failure}")
        return BackgroundBatchRow(number, error is None, round(time.monotonic() - started, 2), error,
                                  left_open=left_open)

    def _executor(self, number: int, session: str) -> Any:
        from je_auto_control.utils.executor.child_executor import child_executor
        executor = child_executor(self._commands, self._macros)
        executor.variables.update_many(self._variables)
        executor.variables.update_many({"row": self._rows[number], "row_number": number, "session": session})
        return executor


def _open_when_there_is_room(mode: str) -> str:
    """Open a desktop, waiting for a place while others hold them all; the session's name."""
    deadline = time.monotonic() + PLACE_WAIT_S
    while True:
        try:
            return str(sessions.open_background_desktop(None, mode)["session"])
        except BackgroundDesktopBusy:
            if time.monotonic() >= deadline:
                raise
        cancellation_checkpoint()
        pause(_PLACE_POLL_S)


def _close(session: str) -> Optional[str]:
    """Close a row's desktop; why it is still open, or ``None``. The actions, or the user, may have closed it."""
    try:
        sessions.close_background_desktop(session)
    except (AutoControlException, OSError) as error:
        if sessions.session_open(session):
            autocontrol_logger.warning("background batch: desktop %s could not be closed: %r", session, error)
            return f"{type(error).__name__}: {error}"
    return None


def _checked_rows(rows: Rows) -> List[Dict[str, Any]]:
    from je_auto_control.utils.data_source import load_rows
    source = rows_of_file(rows) if isinstance(rows, (str, os.PathLike)) else rows
    listed = load_rows(dict(source)) if isinstance(source, Mapping) else source
    if not isinstance(listed, (list, tuple)) or not listed:
        raise BackgroundDesktopError("rows is a non-empty list of objects, a data source or a file that has rows")
    if len(listed) > MAX_ROWS:
        raise BackgroundDesktopError(f"a batch takes at most {MAX_ROWS} rows, not {len(listed)}")
    bad = [number for number, row in enumerate(listed) if not isinstance(row, Mapping)]
    if bad:
        raise BackgroundDesktopError(f"every row is an object; not so at {bad[:10]}")
    return [dict(row) for row in listed]


def _checked_actions(actions: Any) -> List[Any]:
    """The action list, every command in it known: found out before a desktop is opened, not once for each row."""
    from je_auto_control.utils.executor.action_executor import _running_executor
    from je_auto_control.utils.executor.action_schema import validate_actions
    if isinstance(actions, (str, os.PathLike)):
        from je_auto_control.utils.json.json_file import read_executable_action_json
        actions = read_executable_action_json(os.fspath(actions))
    if isinstance(actions, Mapping):
        actions = actions.get("auto_control")               # an action file may be an object that holds the list
    if not isinstance(actions, (list, tuple)) or not actions:
        raise BackgroundDesktopError("actions is a non-empty action list, or the path of an action file")
    validate_actions(actions, _running_executor().known_commands())
    return list(actions)


def _checked_parallel(max_parallel: Any) -> int:
    if isinstance(max_parallel, bool) or not isinstance(max_parallel, int) \
            or not 1 <= max_parallel <= sessions.MAX_SESSIONS:
        raise BackgroundDesktopError(f"max_parallel is from 1 to {sessions.MAX_SESSIONS}, not {max_parallel!r}")
    return min(max_parallel, machine_limit())


def _run_all(batch: _Batch, numbers: List[int], workers: int,
             on_row: Optional[Callable[[int, int], None]]) -> List[BackgroundBatchRow]:
    """Run the rows on ``workers`` threads; the first stop or unexpected error keeps the rest from starting."""
    outcomes: List[BackgroundBatchRow] = []
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="background-batch") as pool:
        futures = [pool.submit(copy_context().run, batch.run_row, number) for number in numbers]
        try:
            for future in as_completed(futures):
                outcomes.append(future.result())
                if on_row is not None:
                    on_row(len(outcomes), len(numbers))
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return outcomes


def run_background_batch(actions: Actions, rows: Rows, max_parallel: int = 4, mode: str = "hidden",
                         record_path: Optional[Union[str, "os.PathLike[str]"]] = None, only_failed: bool = False,
                         on_row: Optional[Callable[[int, int], None]] = None) -> BackgroundBatchReport:
    """Run ``actions`` once for each of ``rows``, each on its own background desktop, ``max_parallel`` at a time.

    ``actions`` is an action list or the path of an action file (checked for its signature like any that runs).
    ``rows`` is a list of objects, a data source (``{"kind": "sqlite", ...}``, see :func:`load_rows`) or the path
    of a ``.csv``, ``.json`` or ``.xlsx`` file. The actions see ``${row...}``, ``${row_number}`` (from 0) and
    ``${session}``. ``record_path`` names a new file to keep the outcomes in; with ``only_failed`` it is the
    record of an earlier batch over the same rows, and those that passed are left out. ``on_row(done, of)`` is
    called as each row ends. A row's failure is in the report; a stopped run raises, and its record says how far
    it came.
    """
    listed, checked, parallel = _checked_rows(rows), _checked_actions(actions), _checked_parallel(max_parallel)
    began = time.monotonic()
    record = _Record(record_path, listed, bool(only_failed))
    numbers = [number for number in range(len(listed)) if number not in record.passed]
    outcomes = [BackgroundBatchRow(number, True, seconds, earlier=True) for number, seconds in record.passed.items()]
    if numbers:
        batch = _Batch(checked, listed, mode, record)
        outcomes += _run_all(batch, numbers, min(parallel, len(numbers)), on_row)
    report = BackgroundBatchReport(sorted(outcomes, key=lambda entry: entry.row), round(time.monotonic() - began, 2),
                                   str(record.path) if record.path is not None else None)
    autocontrol_logger.info("background batch: %d of %d rows passed", len(listed) - len(report.failures), len(listed))
    return report


def rows_of_file(path: Union[str, "os.PathLike[str]"]) -> Dict[str, Any]:
    """The data source for a ``.csv``, ``.json`` or ``.xlsx`` file, by its ending."""
    kinds: Tuple[Tuple[str, str], ...] = ((".csv", "csv"), (".json", "json"), (".xlsx", "excel"))
    name = os.fspath(path)
    for ending, kind in kinds:
        if name.lower().endswith(ending):
            return {"kind": kind, "path": name}
    raise BackgroundDesktopError(f"{name!r} is not a .csv, .json or .xlsx file")
