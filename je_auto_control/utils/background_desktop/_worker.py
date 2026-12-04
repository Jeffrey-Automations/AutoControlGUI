"""The one thread attached to a background desktop; every call that touches its windows runs there.

``SetThreadDesktop`` moves only the calling thread, and only a thread that owns
no window or hook yet, so each desktop gets a fresh thread of its own. Window
enumeration, ``PrintWindow``, posted input and UI Automation all run on it:
from any other thread the desktop's windows are out of reach.
"""
import queue
import threading
from concurrent.futures import Future
from typing import Any, Callable, Optional, Tuple

from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

#: How long a caller waits for one call before giving up on it.
CALL_TIMEOUT_S = 30.0
#: How long opening waits for the thread to attach itself to the desktop.
ATTACH_TIMEOUT_S = 5.0

_Call = Tuple[Callable[..., Any], Tuple[Any, ...], "Future[Any]"]


class DesktopThread:
    """Run callables on a thread attached to one desktop, one at a time, in order."""

    def __init__(self, attach: Callable[[], Optional[str]], name: str) -> None:
        """Start the thread; ``attach`` runs first on it and answers an error text, or ``None``."""
        self._calls: "queue.Queue[Optional[_Call]]" = queue.Queue()
        self._attached = threading.Event()
        self._attach_error: Optional[str] = None
        self._thread = threading.Thread(target=self._run, args=(attach,), name=f"background-desktop-{name}",
                                        daemon=True)
        self._thread.start()
        if not self._attached.wait(ATTACH_TIMEOUT_S):
            self.stop()
            raise BackgroundDesktopError(f"the thread for desktop {name!r} did not start")
        if self._attach_error is not None:
            self._thread.join(ATTACH_TIMEOUT_S)
            raise BackgroundDesktopError(self._attach_error)

    def _run(self, attach: Callable[[], Optional[str]]) -> None:
        self._attach_error = attach()
        self._attached.set()
        if self._attach_error is not None:
            return
        while True:
            item = self._calls.get()
            if item is None:
                return
            function, args, future = item
            if not future.set_running_or_notify_cancel():
                continue
            try:
                future.set_result(function(*args))
            except Exception as error:  # noqa: BLE001  # reason: handed to the caller, who re-raises it
                future.set_exception(error)

    def call(self, function: Callable[..., Any], *args: Any, timeout: float = CALL_TIMEOUT_S) -> Any:
        """Run ``function(*args)`` on the desktop's thread and return what it returns (or raise what it raised)."""
        if not self._thread.is_alive():
            raise BackgroundDesktopError("the background desktop is closed")
        future: "Future[Any]" = Future()
        self._calls.put((function, args, future))
        return future.result(timeout)

    def stop(self) -> None:
        """Let the thread finish the calls queued before this one, then end."""
        self._calls.put(None)
        if self._thread is not threading.current_thread():
            self._thread.join(ATTACH_TIMEOUT_S)
