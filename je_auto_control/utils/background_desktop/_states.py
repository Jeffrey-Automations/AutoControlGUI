"""The state pages of a background desktop's programs: one for every launch, read by the session alone.

Every launched program finds a page in its environment. Most never use it; one that publishes its state there
(:mod:`je_auto_control.utils.state_page`) can be read and waited for without a picture or its controls. The
state counts only while a process of the session that wrote it still runs: what a program said before it ended
says nothing about now.
"""
import threading
import time
from typing import Any, Callable, Dict, Mapping, Optional, Protocol, TypeVar

from je_auto_control.utils.background_desktop._folders import new_folder
from je_auto_control.utils.background_desktop._wait import DEFAULT_WAIT_S
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.executor.run_control import pause
from je_auto_control.utils.logging.logging_instance import autocontrol_logger
from je_auto_control.utils.process_memory.models import FailureReason, MemoryObservationError
from je_auto_control.utils.state_page.page import PageState, StatePage, StatePageError
from je_auto_control.utils.timeouts import clamp_poll_interval, deadline_after


class _WithFields(Protocol):
    @property
    def fields(self) -> Mapping[str, Any]: ...


_State = TypeVar("_State", bound=_WithFields)


class ProgramStates:
    """The pages of one session, by the process number each launch returned."""

    def __init__(self, runs_here: Callable[[int], bool], made: Callable[[str], None] = lambda _folder: None) -> None:
        """``runs_here`` says whether a process is one of the session's and runs; ``made`` hears of new folders."""
        self._runs_here, self._made = runs_here, made
        self._pages: Dict[int, StatePage] = {}
        self._lock = threading.Lock()

    def new_page(self) -> Optional[StatePage]:
        """A page for a program about to be launched; without one (a full disk) it is launched all the same."""
        try:
            folder = new_folder("state")
            self._made(folder)
            return StatePage(folder)
        except OSError as error:
            autocontrol_logger.warning("a program is launched without a state page: %r", error)
            return None

    def launched(self, pid: int, page: Optional[StatePage]) -> None:
        """Keep the page of a program that has started."""
        if page is not None:
            with self._lock:
                self._pages[pid] = page

    def _chosen(self, program: Optional[int]) -> Dict[int, StatePage]:
        with self._lock:
            pages = dict(self._pages)
        if program is None:
            return pages
        if program not in pages:
            raise BackgroundDesktopError(f"no program {program} was launched on this background desktop")
        return {program: pages[program]}

    def read(self, program: Optional[int] = None) -> PageState:
        """The state published last: by the program whose launch returned ``program``, or by the only one running
        here that publishes any."""
        found, missing = [], StatePageError(FailureReason.UNSUPPORTED, "no program was launched here")
        for page in self._chosen(program).values():
            try:
                found.append(page.read())
            except StatePageError as error:
                missing = error
        if not found:
            raise missing
        running = [state for state in found if self._runs_here(state.program)]
        if not running:
            raise StatePageError(FailureReason.TARGET_CHANGED, "the program that published its state has ended")
        if len(running) > 1:
            raise BackgroundDesktopError("several programs publish a state here; name one with program")
        return running[0]

    def _any_runs(self, program: Optional[int]) -> bool:
        return any(self._runs_here(pid) for pid in self._chosen(program))

    def wait(self, expect: Mapping[str, Any], program: Optional[int] = None, timeout: float = DEFAULT_WAIT_S,
             poll: float = 0.1) -> PageState:
        """The first state whose fields hold every expected value, type included (``True`` is not ``1``)."""
        return wait_for_fields(lambda: self.read(program), lambda: self._any_runs(program), expect, timeout, poll)

    def close(self) -> None:
        """Delete every page."""
        with self._lock:
            pages, self._pages = list(self._pages.values()), {}
        for page in pages:
            page.close()


def wait_for_fields(read: Callable[[], _State], any_runs: Callable[[], bool], expect: Mapping[str, Any],
                    timeout: float, poll: float) -> _State:
    """The first state ``read`` returns whose fields hold every expected value; a read that fails is tried
    again, unless no program is left (``any_runs``) that could still get there."""
    poll = clamp_poll_interval(poll)
    deadline = deadline_after(time.monotonic(), timeout)
    while True:
        state, trouble = None, ""
        try:
            state = read()
        except MemoryObservationError as error:
            if error.reason is FailureReason.TARGET_CHANGED and not any_runs():
                raise
            trouble = str(error)
        if state is not None and holds(state.fields, expect):
            return state
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            if state is not None:
                trouble = f"it holds { {name: state.fields.get(name) for name in expect} }"
            raise BackgroundDesktopTimeout(f"the program's state did not become {dict(expect)} within "
                                           f"{float(timeout):g} s; {trouble}")
        pause(min(poll, remaining), time.sleep)


def holds(fields: Mapping[str, Any], expect: Mapping[str, Any]) -> bool:
    """Whether every expected field is there with that very value and type."""
    return all(name in fields and type(fields[name]) is type(value) and fields[name] == value
               for name, value in expect.items())
