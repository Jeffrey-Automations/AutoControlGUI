"""A turn with the clipboard for a program on a background desktop, after which the user has theirs back.

Windows has one clipboard for every desktop, so pasting into a program, or having it copy, goes over what
the user copied and over what another session is about to paste. A turn is therefore taken by one session
on the machine at a time, and puts back what was there. What makes that safe rather than likely:

- **Pasting.** The text is only promised to the clipboard, by a window of this module's own. Windows asks
  that window for it at the moment somebody reads it and says which window reads, so the clipboard is given
  back when the program has read the text: neither before, which would paste the user's own copy into the
  program, nor after a guessed delay.
- **Copying.** The program's copy is told from the user's by the process that owns the clipboard. Something
  the user copies meanwhile is what they get back.
- **Giving back** happens with the clipboard held open, and only while it still belongs to this turn. A
  newer copy of the user's is left alone, and the result says so.

A clipboard that could not be put back whole is refused before anything is touched (:mod:`._clipboard`).
"""
import ctypes
import re
import sys
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from je_auto_control.utils.background_desktop._clipboard import (
    CF_UNICODETEXT, ClipboardApi, Saved, opened, put_back, take_off,
)
from je_auto_control.utils.background_desktop._screen import _WNDPROC, _WindowClass, _user32
from je_auto_control.utils.background_desktop._slots import _folder
from je_auto_control.utils.background_desktop.errors import (
    BackgroundDesktopClipboard, BackgroundDesktopError, BackgroundDesktopTimeout,
)
from je_auto_control.utils.exception.cancellation import cancellation_checkpoint
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.executor.run_control import checkpoint
from je_auto_control.utils.json_store.json_store import _try_os_lock
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

if sys.platform != "win32":
    raise ImportError("only on Windows do background desktops share the user's clipboard")

#: How long to wait while another session has its turn.
TURN_WAIT_S = 30.0
#: How long a program has to read what it was told to paste, or to copy.
ANSWER_WAIT_S = 5.0
#: How long the program gets once it has read, for a second look at the clipboard within the same paste.
_SETTLE_S = 0.15
#: How long it gets when somebody else read the text first: its own reading can then no longer be seen.
_UNSEEN_S = 1.0
_POLL_S = 0.01
_HWND_MESSAGE = -3
_WM_CLOSE, _WM_RENDERFORMAT = 0x0010, 0x0305
#: How long giving the clipboard back waits for a program that has it open: the user's copy is at stake.
_GIVE_BACK_WAIT_S = 30.0


def _pause() -> None:
    """Wait a moment, unless the run was stopped."""
    checkpoint()
    cancellation_checkpoint()
    time.sleep(_POLL_S)


@contextmanager
def machine_turn(wait_s: float = TURN_WAIT_S) -> Iterator[None]:
    """Hold the machine's one turn with the clipboard; a process that dies lets go of it."""
    folder = _folder()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stream = (folder / "clipboard.lock").open("a+b")
    except OSError as error:
        raise BackgroundDesktopClipboard(f"no turn with the clipboard could be taken: {error}") from error
    with stream:                                    # closing the file lets go of its lock
        deadline = time.monotonic() + wait_s
        while not _try_os_lock(stream.fileno()):
            if time.monotonic() >= deadline:
                raise BackgroundDesktopTimeout(f"another background desktop has had the clipboard for {wait_s:g} s")
            _pause()
        yield


class _Offer:
    """A window nobody sees that takes over the clipboard and promises one text to whoever reads it."""

    def __init__(self, api: ClipboardApi, text: str, ours: Callable[[int], bool]) -> None:
        self.window: Optional[int] = None
        self.saved = Saved((), ())
        self.read = threading.Event()               # by anybody
        self.read_by_program = False
        self._api, self._ours = api, ours
        # Windows programs end a line with both characters; an edit control shows no line break without them.
        self._payload = (re.sub("\r?\n", "\r\n", text) + "\0").encode("utf-16-le", "surrogatepass")
        self._user32 = _user32()
        self._procedure = _WNDPROC(self._on_message)
        self._ready = threading.Event()
        self._error: Optional[Exception] = None
        self._thread = threading.Thread(target=self._run, name="background-desktop-clipboard", daemon=True)
        self._thread.start()
        self._ready.wait()
        if self._error is not None:
            self._thread.join()
            raise self._error

    def _run(self) -> None:
        """The window's thread: make it, take the clipboard over, then answer whoever reads."""
        name = f"AutoControlClipboard{id(self)}"
        window_class = _WindowClass(lpfnWndProc=self._procedure, lpszClassName=name)
        self._user32.RegisterClassW(ctypes.byref(window_class))
        try:
            self.window = self._user32.CreateWindowExW(0, name, "", 0, 0, 0, 0, 0, _HWND_MESSAGE, None, None, None)
            self._take_over()
        except (OSError, RuntimeError, AutoControlException) as error:
            self._error = error
            self._user32.DestroyWindow(self.window)
        finally:
            self._ready.set()
        message = wintypes.MSG()
        while self._error is None and self._user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            self._user32.DispatchMessageW(ctypes.byref(message))
        self._user32.UnregisterClassW(name, None)

    def _take_over(self) -> None:
        """Take off what the user has there and promise the text, without letting go of the clipboard between."""
        if not self._api.owner_answers():
            raise BackgroundDesktopClipboard("the program that filled the clipboard is not answering, so what is on "
                                             "it could not be put back afterwards; it was left alone")
        with opened(self._api, self.window):
            self.saved = take_off(self._api)
            self._api.user32.EmptyClipboard()
            self._api.leave_out_of_histories()
            self._api.promise(CF_UNICODETEXT)

    def _on_message(self, window: int, message: int, wparam: int, lparam: int) -> int:
        if message == _WM_RENDERFORMAT:             # the reader has the clipboard open, and waits for this
            reader = self._api.process_of(self._api.user32.GetOpenClipboardWindow())
            self._api.write(CF_UNICODETEXT, self._payload)
            self.read_by_program = bool(reader) and self._ours(reader)
            self.read.set()
            return 0
        if message == _WM_CLOSE:
            self._user32.DestroyWindow(window)
            self._user32.PostQuitMessage(0)
            return 0
        return int(self._user32.DefWindowProcW(window, message, wparam, lparam))

    def close(self) -> None:
        """Destroy the window; what was put back on the clipboard stays."""
        self._user32.PostMessageW(wintypes.HWND(self.window), _WM_CLOSE, 0, 0)
        self._thread.join(ANSWER_WAIT_S)


class ClipboardTurns:
    """Pastes into and copies out of one desktop's programs, each in a turn of its own."""

    def __init__(self, ours: Callable[[int], bool]) -> None:
        """``ours`` says whether a process is one of the desktop's own."""
        self._ours = ours
        self._api = ClipboardApi()

    def paste(self, text: str, press: Callable[[], Any], handled: Callable[[], Any],
              timeout: float = ANSWER_WAIT_S) -> Dict[str, Any]:
        """Have the program paste ``text``: ``press`` tells it to, ``handled`` returns once it has done what it
        was told. Raises :class:`BackgroundDesktopTimeout` when it reads nothing within ``timeout``."""
        if "\0" in text:
            raise BackgroundDesktopError("a text on the clipboard ends at a null character, so it holds none")
        with machine_turn():
            started = time.monotonic()
            offer = _Offer(self._api, text, self._ours)
            try:
                press()
                was_read = self._wait_for_reader(offer, timeout)
                if was_read:
                    handled()
                    time.sleep(_SETTLE_S if offer.read_by_program else _UNSEEN_S)
            finally:
                try:
                    given_back = self._give_back(offer)
                finally:
                    offer.close()
        if not was_read:
            raise BackgroundDesktopTimeout(
                f"the program read nothing from the clipboard within {timeout:g} s of being told to paste; the user's "
                "own copy is back, and a program that was only busy will paste that")
        return {"pasted": len(text), "read_by": "program" if offer.read_by_program else "unknown", **given_back,
                "held_ms": round((time.monotonic() - started) * 1000)}

    @staticmethod
    def _wait_for_reader(offer: _Offer, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while not offer.read.is_set() and time.monotonic() < deadline:
            _pause()
        return offer.read.is_set()

    def _give_back(self, offer: _Offer) -> Dict[str, Any]:
        with opened(self._api, wait_s=_GIVE_BACK_WAIT_S):
            window, process = self._api.owner()
            if window != offer.window and not self._ours(process):
                return {"clipboard": "newer copy kept"}
            return self._restore(offer.saved)

    def _restore(self, saved: Saved) -> Dict[str, Any]:
        missing = [*saved.left_out, *put_back(self._api, saved)]
        if missing:
            autocontrol_logger.warning("not put back on the clipboard: %s", ", ".join(missing))
        return {"clipboard": "restored", **({"not_restored": missing} if missing else {})}

    def copy(self, press: Callable[[], Any], handled: Callable[[], Any],
             timeout: float = ANSWER_WAIT_S) -> Dict[str, Any]:
        """Have the program copy, and return the text it copied. Raises :class:`BackgroundDesktopTimeout` when it
        copies nothing within ``timeout``, and :class:`BackgroundDesktopError` when it copies no text."""
        with machine_turn():
            started = time.monotonic()
            saved, before = self._look()
            press()
            saved = self._wait_for_copy(saved, before, timeout)
            handled()
            self._wait_until_steady()
            text, formats, given_back = self._collect(saved)
        if text is None:
            raise BackgroundDesktopError(f"the program copied no text, only {', '.join(formats) or 'nothing readable'}")
        return {"text": text, **given_back, "held_ms": round((time.monotonic() - started) * 1000)}

    def _look(self) -> Tuple[Saved, int]:
        """What is on the clipboard now, still there, and the number it has."""
        if not self._api.owner_answers():
            raise BackgroundDesktopClipboard("the program that filled the clipboard is not answering, so what is on "
                                             "it could not be put back afterwards; it was left alone")
        with opened(self._api):
            return take_off(self._api), self._api.sequence()

    def _copied(self) -> bool:
        """Whether the clipboard is the program's: its own window filled it, or nobody said whose did."""
        window, process = self._api.owner()
        return not window or self._ours(process)

    def _wait_for_copy(self, saved: Saved, before: int, timeout: float) -> Saved:
        """Return once the program has copied; what the user copies while it has not is theirs to get back."""
        deadline = time.monotonic() + timeout
        while True:
            if self._api.sequence() != before:
                if self._copied():
                    return saved
                saved, before = self._look()
            if time.monotonic() >= deadline:
                raise BackgroundDesktopTimeout(f"the program copied nothing within {timeout:g} s of being told to; "
                                               "the clipboard is as it was")
            _pause()

    def _wait_until_steady(self) -> None:
        """Return once nothing more is being put on the clipboard; some programs fill it in several goes."""
        deadline = time.monotonic() + _UNSEEN_S
        last = -1
        while last != self._api.sequence() and time.monotonic() < deadline:
            last = self._api.sequence()
            time.sleep(_SETTLE_S / 3)

    def _collect(self, saved: Saved) -> Tuple[Optional[str], List[str], Dict[str, Any]]:
        """The program's text and what else it copied, with the user's copy put back in its place."""
        with opened(self._api, wait_s=_GIVE_BACK_WAIT_S):
            if not self._copied():
                raise BackgroundDesktopClipboard("something else was copied before the program's copy could be read; "
                                                 "it was left on the clipboard")
            offered = self._api.offered()
            data = self._api.read(CF_UNICODETEXT)
            formats = [self._api.name(number) for number in offered]
            given_back = self._restore(saved)
        if data is None:
            return None, formats, given_back
        text = data[:len(data) - len(data) % 2].decode("utf-16-le", errors="replace")
        return text.split("\0", 1)[0], formats, given_back


__all__ = ["ANSWER_WAIT_S", "ClipboardTurns", "TURN_WAIT_S", "machine_turn"]
