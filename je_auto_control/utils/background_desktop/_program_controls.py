"""The control pages of a background desktop's programs: one for every launch, written by the session alone.

Every launched program finds a control page in its environment beside its state page. Most never use it; one
that reads it (:mod:`je_auto_control.utils.state_page.subscriber`) is given named commands and decides for
itself what to do with them. The host only writes to the page it made and shared; it never changes the
program's own memory. A command written to a program that has ended, or one that never reads its page, simply
has no effect.
"""
import threading
from typing import Any, Callable, Dict, Mapping, Optional

from je_auto_control.utils.background_desktop._folders import new_folder
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.logging.logging_instance import autocontrol_logger
from je_auto_control.utils.state_page.control import ControlPage
from je_auto_control.utils.state_page.subscriber import ControlSpec


class ProgramControls:
    """The control pages of one session, by the process number each launch returned."""

    def __init__(self, runs_here: Callable[[int], bool], made: Callable[[str], None] = lambda _folder: None) -> None:
        """``runs_here`` says whether a process is one of the session's and runs; ``made`` hears of new folders."""
        self._runs_here, self._made = runs_here, made
        self._pages: Dict[int, ControlPage] = {}
        self._lock = threading.Lock()

    def new_page(self, schema: str = "control", version: int = 1) -> Optional[ControlPage]:
        """A control page for a program about to be launched; without one (a full disk) it is launched anyway."""
        try:
            folder = new_folder("control")
            self._made(folder)
            return ControlPage(folder, schema, version)
        except OSError as error:
            autocontrol_logger.warning("a program is launched without a control page: %r", error)
            return None

    def launched(self, pid: int, page: Optional[ControlPage]) -> None:
        """Keep the control page of a program that has started."""
        if page is not None:
            with self._lock:
                self._pages[pid] = page

    def _chosen(self, program: Optional[int]) -> int:
        with self._lock:
            pages = dict(self._pages)
        running = [pid for pid in pages if self._runs_here(pid)]
        if program is not None:
            if program not in pages:
                raise BackgroundDesktopError(f"no program {program} was launched on this background desktop")
            return program
        if not running:
            raise BackgroundDesktopError("no program is running here to write a command to")
        if len(running) > 1:
            raise BackgroundDesktopError("several programs run here; name one with program")
        return running[0]

    def write(self, fields: Mapping[str, Any], program: Optional[int] = None, spec: Optional[ControlSpec] = None,
              schema: Optional[str] = None, version: Optional[int] = None) -> Dict[str, Any]:
        """Write a command to a program's control page: the one whose launch returned ``program``, or the only
        one running here. The program reads it only if it opened the page; the write is otherwise without effect."""
        pid = self._chosen(program)
        with self._lock:
            page = self._pages.get(pid)
        if page is None:
            raise BackgroundDesktopError(f"no program {pid} was launched on this background desktop")
        return {"program": pid, **page.write(fields, spec, schema, version)}

    def close(self) -> None:
        """Delete every page."""
        with self._lock:
            pages, self._pages = list(self._pages.values()), {}
        for page in pages:
            page.close()


__all__ = ["ProgramControls"]
