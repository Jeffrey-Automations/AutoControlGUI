"""The one thread attached to a background desktop; every call that touches its windows runs there.

``SetThreadDesktop`` moves only the calling thread, and only a thread that owns
no window or hook yet, so each desktop gets a fresh thread of its own. Window
enumeration, ``PrintWindow``, posted input and UI Automation all run on it:
from any other thread the desktop's windows are out of reach.

A program that stops answering can hold that thread inside one call. The call's
caller gives up after its limit; the call itself cannot be interrupted, so from
then until it returns the thread refuses every other call at once instead of
letting each wait its own limit out. A call nobody waits for any more sends
nothing: one still queued never starts, and one already running asks
:func:`check_wanted` before it acts. A caller waits in short slices while a run
may be stopped (``StopToken``, ``CancellationToken``), so a stop ends the wait.
"""
import queue
import threading
import time
from concurrent.futures import CancelledError, Future
from typing import Any, Callable, Optional, Tuple

from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.exception.cancellation import cancellation_checkpoint, current_cancellation_token
from je_auto_control.utils.executor.run_control import checkpoint, current_stop_token
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: How long a caller waits for one call before giving up on it.
CALL_TIMEOUT_S = 30.0
#: How long opening waits for the thread to attach itself to the desktop.
ATTACH_TIMEOUT_S = 5.0
#: How long ending waits for the thread to come out of the call it is in.
END_TIMEOUT_S = 5.0
#: How often a waiting caller looks whether its run was stopped.
_STOP_POLL_S = 0.1


class _Call:
    """One call, the future its caller waits on, and whether the caller still does."""

    def __init__(self, function: Callable[..., Any], args: Tuple[Any, ...]) -> None:
        self.function, self.args = function, args
        self.future: "Future[Any]" = Future()
        self.abandoned = threading.Event()
        self.started_at = 0.0


_running = threading.local()


def check_wanted() -> None:
    """Raise when the call running on this thread was given up on: what it would do next is no longer wanted."""
    call: Optional[_Call] = getattr(_running, "call", None)
    if call is not None and call.abandoned.is_set():
        raise BackgroundDesktopTimeout("the caller stopped waiting for this call; it does nothing more")


class DesktopThread:
    """Run callables on a thread attached to one desktop, one at a time, in order."""

    def __init__(self, attach: Callable[[], Optional[str]], name: str,
                 detach: Optional[Callable[[], None]] = None) -> None:
        """Start the thread; ``attach`` runs first on it and answers an error text, or ``None``; ``detach``
        runs last on it, to let go of what only this thread may."""
        self.name = name
        self._calls: "queue.Queue[Optional[_Call]]" = queue.Queue()
        self._lock = threading.Lock()
        self._ending = False
        self._current: Optional[_Call] = None
        self._stuck: Optional[_Call] = None
        self._detach = detach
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

    @property
    def busy(self) -> bool:
        """Whether a call is running now."""
        return self._current is not None

    @property
    def answering(self) -> bool:
        """Whether calls are taken: ``False`` while one its caller gave up on still runs."""
        return self._stuck is None

    # --- on the thread -------------------------------------------------------

    def _run(self, attach: Callable[[], Optional[str]]) -> None:
        self._attach_error = attach()
        self._attached.set()
        if self._attach_error is not None:
            self._refuse_the_rest()
            return
        while True:
            call = self._calls.get()
            if call is None:
                break
            self._perform(call)
        self._refuse_the_rest()
        if self._detach is not None:
            try:
                self._detach()
            except Exception as error:  # noqa: BLE001  # reason: logged; the thread ends either way
                autocontrol_logger.warning("background desktop %s: its thread could not let go of everything: %r",
                                           self.name, error)

    def _perform(self, call: _Call) -> None:
        if not call.future.set_running_or_notify_cancel():
            return
        call.started_at = time.monotonic()
        self._current = _running.call = call
        try:
            call.future.set_result(call.function(*call.args))
        except Exception as error:  # noqa: BLE001  # reason: handed to the caller, who re-raises it
            call.future.set_exception(error)
        finally:
            _running.call = self._current = None
            with self._lock:
                if self._stuck is call:
                    self._stuck = None

    def _refuse_the_rest(self) -> None:
        """Take no more calls, and tell the callers of those still queued."""
        with self._lock:
            self._ending = True
        while True:
            try:
                call = self._calls.get_nowait()
            except queue.Empty:
                return
            if call is not None:
                call.future.cancel()

    # --- the callers' side ---------------------------------------------------

    def call(self, function: Callable[..., Any], *args: Any, timeout: float = CALL_TIMEOUT_S) -> Any:
        """Run ``function(*args)`` on the desktop's thread and return what it returns (or raise what it raised).

        Raises :class:`BackgroundDesktopTimeout` after ``timeout`` seconds, and at once while an earlier
        call that ran out of time is still inside its program.
        """
        call = _Call(function, args)
        with self._lock:
            if self._ending:
                raise BackgroundDesktopError("the background desktop is closed")
            if self._stuck is not None:
                waited = time.monotonic() - self._stuck.started_at
                raise BackgroundDesktopTimeout(f"background desktop {self.name} is not answering: a program there has "
                                               f"held an earlier call for {waited:.0f} s")
            self._calls.put(call)
        try:
            error = self._outcome(call, timeout)
        except BaseException:
            self._give_up(call)
            raise
        if error is not None:
            raise error
        return call.future.result()

    def _outcome(self, call: _Call, timeout: float) -> Optional[BaseException]:
        """Wait for the call to end; the exception it raised, or ``None``."""
        watched = current_stop_token() is not None or current_cancellation_token() is not None
        deadline = time.monotonic() + timeout
        while True:
            remaining = max(0.0, deadline - time.monotonic())
            try:
                return call.future.exception(min(remaining, _STOP_POLL_S) if watched else remaining)
            except CancelledError:
                raise BackgroundDesktopError("the background desktop is closed") from None
            except TimeoutError:
                checkpoint()
                cancellation_checkpoint()
                if time.monotonic() >= deadline:
                    self._mark_stuck(call)
                    raise BackgroundDesktopTimeout(f"background desktop {self.name}: no answer from its program "
                                                   f"within {timeout:g} s") from None

    def _mark_stuck(self, call: _Call) -> None:
        with self._lock:
            if self._current is call:
                self._stuck = call

    @staticmethod
    def _give_up(call: _Call) -> None:
        call.abandoned.set()
        call.future.cancel()

    def stop(self, wait_s: Optional[float] = None) -> bool:
        """Take no more calls, let those already queued finish, then end; whether the thread has ended.

        ``False`` when a program still holds it after ``wait_s`` (:data:`END_TIMEOUT_S`): it ends once that
        call returns.
        """
        with self._lock:
            self._ending = True
        self._calls.put(None)
        if self._thread is threading.current_thread():
            return False
        self._thread.join(END_TIMEOUT_S if wait_s is None else wait_s)
        return not self._thread.is_alive()

    def join(self) -> None:
        """Wait, however long it takes, for the thread to end."""
        self._thread.join()
