"""Several background desktops at once: what a stuck one, a closing one and an opening one do to the others.

The desktop's thread, the sessions kept by name and the waiting command need no
desktop, so stand-ins show each rule: a call that outlives its limit never runs
later and its session refuses the next ones at once, a stop ends a wait at once,
opening one holds no other up, and closing goes through every step whatever fails.
"""
import sys
import threading
import time

import pytest

from je_auto_control.utils.background_desktop import _worker, sessions
from je_auto_control.utils.background_desktop._wait import wait_for_window
from je_auto_control.utils.background_desktop._worker import DesktopThread
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError, BackgroundDesktopTimeout
from je_auto_control.utils.exception.cancellation import CancellationToken, cancellation_scope
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.executor.run_control import ExecutionStopped, StopToken, stoppable_run

_WINDOWS = sys.platform == "win32"


# --- one desktop's thread ----------------------------------------------------

@pytest.fixture
def worker():
    made = DesktopThread(lambda: None, "test")
    yield made
    made.stop()


@pytest.fixture
def stuck(worker):
    """A worker whose thread waits for a program that does not answer, its caller having given up."""
    release = threading.Event()
    with pytest.raises(BackgroundDesktopTimeout):
        worker.call(release.wait, timeout=0.05)
    yield release
    release.set()


def test_a_call_that_outlives_its_limit_raises_the_frameworks_own_timeout(worker):
    release = threading.Event()
    with pytest.raises(BackgroundDesktopTimeout) as caught:
        worker.call(release.wait, timeout=0.05)
    release.set()
    assert isinstance(caught.value, AutoControlException)
    assert isinstance(caught.value, BackgroundDesktopError)
    assert isinstance(caught.value, TimeoutError)           # what callers caught before


def test_a_queued_call_its_caller_gave_up_on_never_runs(worker):
    release, ran = threading.Event(), []
    first = threading.Thread(target=worker.call, args=(release.wait,))
    first.start()
    with pytest.raises(BackgroundDesktopTimeout):
        worker.call(ran.append, "late", timeout=0.05)
    release.set()
    first.join()
    assert worker.call(lambda: "next") == "next"            # in order: the late one would have run before it
    assert ran == []


def test_a_running_call_its_caller_gave_up_on_sends_nothing_more(worker):
    release, sent = threading.Event(), []

    def slow_click():
        release.wait()
        _worker.check_wanted()
        sent.append("click")

    with pytest.raises(BackgroundDesktopTimeout):
        worker.call(slow_click, timeout=0.05)
    release.set()
    _until(lambda: worker.answering)
    assert sent == []


def test_a_stuck_thread_refuses_later_calls_at_once_and_takes_them_again_once_it_answers(worker, stuck):
    started = time.monotonic()
    with pytest.raises(BackgroundDesktopTimeout, match="not answering"):
        worker.call(lambda: "never")
    assert time.monotonic() - started < 1.0
    assert not worker.answering
    stuck.set()
    _until(lambda: worker.answering)
    assert worker.call(lambda: "again") == "again"


def test_a_timeout_the_called_function_raises_is_its_own(worker):
    def socket_timeout():
        raise TimeoutError("the socket")

    with pytest.raises(TimeoutError, match="the socket"):
        worker.call(socket_timeout)
    assert worker.answering


def test_a_stop_ends_a_wait_at_once(worker):
    release, token, ended = threading.Event(), StopToken("run"), []

    def run():
        with stoppable_run(token=token):
            try:
                worker.call(release.wait)
            except ExecutionStopped:
                ended.append(time.monotonic())

    caller = threading.Thread(target=run)
    caller.start()
    asked = time.monotonic()
    token.stop()
    caller.join(5)
    release.set()
    assert ended
    assert ended[0] - asked < 2.0


def test_a_cancelled_scope_ends_a_wait_at_once(worker):
    from concurrent.futures import CancelledError
    release, token = threading.Event(), CancellationToken(1)
    threading.Timer(0.05, token.cancel).start()
    with cancellation_scope(token), pytest.raises(CancelledError):
        worker.call(release.wait)
    release.set()


def test_a_call_after_the_end_is_refused_and_one_left_waiting_is_told(worker):
    release, told = threading.Event(), []

    def waiting():
        try:
            worker.call(lambda: None)
        except BackgroundDesktopError as error:
            told.append(str(error))

    busy = threading.Thread(target=lambda: worker.call(release.wait))
    busy.start()
    _until(lambda: worker.busy)
    assert worker.stop(0.05) is False                       # still inside the call
    late = threading.Thread(target=waiting)
    late.start()
    late.join(5)
    assert told
    assert "closed" in told[0]
    release.set()
    busy.join(5)
    assert worker.stop() is True


def test_what_the_thread_holds_is_let_go_of_on_the_thread_itself():
    where = []
    made = DesktopThread(lambda: None, "test", lambda: where.append(threading.current_thread().name))
    assert made.stop() is True
    assert where == ["background-desktop-test"]


def _until(met, seconds=5.0):
    deadline = time.monotonic() + seconds
    while not met() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert met()


# --- sessions kept by name ---------------------------------------------------

class _Desktop:
    """A stand-in session: ``slow`` takes a moment to open, ``bad`` cannot be closed the first time."""

    opening = threading.Event()
    finish = threading.Event()
    closed: list = []

    status = "ready"

    def __init__(self, name, mode, _wake):
        self.name, self.mode, self.failures = name or f"made-{id(self)}", mode, 1 if name == "bad" else 0
        if name == "slow":
            _Desktop.opening.set()
            _Desktop.finish.wait(5)
        if name == "broken":
            raise BackgroundDesktopError("no desktop today")

    def processes(self):
        return []

    def windows(self):
        return []

    def close(self):
        if self.failures:
            self.failures -= 1
            raise OSError("its handle would not close")
        _Desktop.closed.append(self.name)
        return {"closed": True}


@pytest.fixture
def desktops(monkeypatch):
    monkeypatch.setattr(sessions, "BackgroundDesktop", _Desktop)
    sessions.close_all_background_desktops()
    _Desktop.opening.clear()
    _Desktop.finish.clear()
    _Desktop.closed = []
    yield _Desktop
    _Desktop.finish.set()
    sessions.close_all_background_desktops()


def _open_names():
    return [entry["session"] for entry in sessions.list_background_desktops()]


def test_opening_one_session_holds_up_no_call_on_another(desktops):
    sessions.open_background_desktop("quick")
    opener = threading.Thread(target=sessions.open_background_desktop, args=("slow",))
    opener.start()
    assert desktops.opening.wait(5)
    started = time.monotonic()
    assert sessions.background_windows("quick") == []
    assert time.monotonic() - started < 1.0
    with pytest.raises(BackgroundDesktopError):              # a name being opened is taken already
        sessions.open_background_desktop("slow")
    desktops.finish.set()
    opener.join(5)
    assert sorted(_open_names()) == ["quick", "slow"]


def test_sessions_being_opened_count_towards_the_limit_and_a_failed_one_does_not(desktops):
    desktops.finish.set()
    for _ in range(sessions.MAX_SESSIONS - 1):
        sessions.open_background_desktop()
    with pytest.raises(BackgroundDesktopError, match="no desktop today"):
        sessions.open_background_desktop("broken")
    sessions.open_background_desktop("last")
    with pytest.raises(BackgroundDesktopError, match="already"):
        sessions.open_background_desktop()


def test_closing_all_goes_on_past_one_that_fails_and_keeps_it_listed(desktops):
    for name in ("first", "bad", "last"):
        sessions.open_background_desktop(name)
    with pytest.raises(BackgroundDesktopError, match="bad"):
        sessions.close_all_background_desktops()
    assert desktops.closed == ["first", "last"]
    assert _open_names() == ["bad"]                          # so that it can be closed again
    assert sessions.close_all_background_desktops() == 1
    assert _open_names() == []


# --- waiting for a window ----------------------------------------------------

class _Shown:
    """A session whose windows and controls are scripted, one entry a look."""

    name, closed = "shown", False

    def __init__(self, windows, controls=(), answers=True):
        self._looks, self._reads, self._answers = list(windows), list(controls), answers

    def windows(self):
        return self._looks.pop(0) if len(self._looks) > 1 else self._looks[0]

    def controls(self, _window=None):
        return self._reads.pop(0) if len(self._reads) > 1 else self._reads[0]

    def answers(self, _window):
        return self._answers

    def processes(self):
        return [{"pid": 42, "running": False, "exit_code": 3}]


_LOGIN = {"window": 7, "title": "Log in", "pid": 42, "rect": [0, 0, 9, 9]}
_MAIN = {"window": 8, "title": "Main", "pid": 42, "rect": [0, 0, 9, 9]}


def _control(name, value=None):
    return {"name": name, "value": value, "role": "text"}


def test_waiting_for_a_window_returns_it_once_it_shows():
    shown = _Shown([[], [_LOGIN], [_LOGIN, _MAIN]])
    result = wait_for_window(shown, "main", timeout=5, poll=0.05)
    assert result["window"] == _MAIN
    assert result["waited"] >= 0


def test_waiting_for_a_window_to_go_returns_once_it_has():
    assert wait_for_window(_Shown([[_LOGIN], [_MAIN]]), "log in", gone=True, timeout=5, poll=0.05)["window"] is None


def test_waiting_for_a_controls_text_looks_at_names_and_values():
    shown = _Shown([[_MAIN]], [[_control("Status")], [_control("Status", "Saved at 10:02")]])
    assert wait_for_window(shown, "main", control_text="saved", timeout=5, poll=0.05)["control"]["name"] == "Status"
    gone = _Shown([[_MAIN]], [[_control("Loading...")], [_control("Ready")]])
    assert wait_for_window(gone, "main", gone=True, control_text="loading", timeout=5, poll=0.05)["control"] is None


def test_a_wait_that_runs_out_says_what_was_there_and_that_the_program_ended():
    with pytest.raises(BackgroundDesktopTimeout) as caught:
        wait_for_window(_Shown([[_LOGIN]]), "main", timeout=0.1, poll=0.05)
    assert "Log in" in str(caught.value)
    assert "exit code 3" in str(caught.value)


def test_a_window_that_does_not_answer_yet_is_not_ready():
    with pytest.raises(BackgroundDesktopTimeout, match="does not answer"):
        wait_for_window(_Shown([[_MAIN]], answers=False), "main", timeout=0.1, poll=0.05)


def test_a_stop_ends_the_wait_for_a_window():
    token = StopToken("run")
    threading.Timer(0.1, token.stop).start()
    started = time.monotonic()
    with stoppable_run(token=token), pytest.raises(ExecutionStopped):
        wait_for_window(_Shown([[]]), "main", timeout=30, poll=5)
    assert time.monotonic() - started < 3.0


# --- closing one that is stuck (Windows) -------------------------------------

@pytest.mark.skipif(not _WINDOWS, reason="hidden desktops are a Windows feature")
def test_a_desktop_whose_thread_is_stuck_still_closes_every_step(monkeypatch, tmp_path):
    from je_auto_control.utils.background_desktop import desktop
    monkeypatch.setattr(_worker, "END_TIMEOUT_S", 0.05)
    made = desktop.BackgroundDesktop()
    profile = tmp_path / "profile"
    profile.mkdir()
    made._profiles.append(str(profile))              # pylint: disable=protected-access  # reason: no browser here
    release = threading.Event()
    with pytest.raises(BackgroundDesktopTimeout):
        made._thread.call(release.wait, timeout=0.05)    # pylint: disable=protected-access  # reason: a program hangs
    result = made.close()
    assert result["closed"] is True
    assert result["released"] is False               # the thread still sits on the desktop
    assert not profile.exists()
    assert made._job is None                         # pylint: disable=protected-access
    release.set()
    _until(lambda: made._handle is None)             # pylint: disable=protected-access  # let go of once it could be
    assert made.close()["closed"] is True


@pytest.mark.skipif(not _WINDOWS, reason="hidden desktops are a Windows feature")
def test_a_step_of_closing_that_fails_does_not_keep_the_rest_from_running(monkeypatch):
    from je_auto_control.utils.background_desktop import desktop
    made = desktop.BackgroundDesktop()

    def refuses():
        raise OSError("a file is held")

    monkeypatch.setattr(made._inside, "close", refuses)      # pylint: disable=protected-access
    assert made.close()["closed"] is True
    assert made._handle is None                              # pylint: disable=protected-access
    assert made._job is None                                 # pylint: disable=protected-access


# --- state each session's thread keeps to itself (Windows) -------------------

@pytest.mark.skipif(not _WINDOWS, reason="posted Win32 input")
def test_the_control_last_clicked_is_remembered_per_session(monkeypatch):
    from je_auto_control.utils.background_desktop import _windows
    monkeypatch.setattr(_windows, "_post", lambda *_message: None)
    monkeypatch.setattr(_windows, "_pressed_while", lambda _target, _button, post: post())
    point = _windows.wintypes.POINT(1, 1)
    first, second = DesktopThread(lambda: None, "first"), DesktopThread(lambda: None, "second")
    try:
        first.call(_windows._client_click, 1, 11, point, "left", False)      # pylint: disable=protected-access
        for top in range(2, 2 + _windows.CLICKED_LIMIT):
            second.call(_windows._client_click, top, top, point, "left", False)  # pylint: disable=protected-access
        assert first.call(_windows.last_clicked, 1) == 11
        assert second.call(_windows.last_clicked, 1) is None
        first.call(_windows._client_click, 5000, 5001, point, "left", False)     # pylint: disable=protected-access
        for top in range(2, 2 + _windows.CLICKED_LIMIT):
            first.call(_windows._client_click, top, top, point, "left", False)   # pylint: disable=protected-access
        assert first.call(_windows.last_clicked, 1) is None      # the oldest goes, not all of them
        assert first.call(_windows.last_clicked, 1 + _windows.CLICKED_LIMIT) is not None
    finally:
        first.stop()
        second.stop()


# --- whose window the foreground goes back to (Windows) ----------------------

@pytest.mark.skipif(not _WINDOWS, reason="off-screen parking is a Windows feature")
def test_a_session_never_takes_another_sessions_window_for_the_users(monkeypatch):
    from je_auto_control.utils.background_desktop import _offscreen
    user, a_window, b_window = 1, 100, 200
    owner = {user: 1, a_window: 10, b_window: 20}
    parkers = []

    def parker(pid):
        made = object.__new__(_offscreen.WindowParker)
        made._user_foreground, made._reclaim_timer, made._reclaim_until = user, 1, 0.0
        made.is_member = lambda candidate: candidate == pid
        made._pid_of = owner.__getitem__
        made.gave = []
        made._give_back = lambda _taken: made.gave.append(made._user_foreground)
        parkers.append(made)
        return made

    monkeypatch.setattr(_offscreen, "_open_parkers", parkers)
    monkeypatch.setattr(_offscreen, "_shown_to_the_user", lambda _hwnd: True)
    first, second = parker(10), parker(20)
    for window in (b_window, a_window):
        for each in (first, second):
            each._on_foreground(window)
    assert first.gave == [user]
    assert second.gave == [user]


@pytest.mark.skipif(not _WINDOWS, reason="off-screen parking is a Windows feature")
def test_a_window_no_screen_shows_is_not_the_users(monkeypatch):
    """Another process's session parks its windows past the screens: this one cannot ask its job, only look."""
    from je_auto_control.utils.background_desktop import _offscreen
    made = object.__new__(_offscreen.WindowParker)
    made._user_foreground = 1
    made.is_member = lambda _pid: False
    made._pid_of = lambda _hwnd: 30
    monkeypatch.setattr(_offscreen, "_open_parkers", [made])
    monkeypatch.setattr(_offscreen, "_shown_to_the_user", lambda hwnd: hwnd == 2)
    made._on_foreground(300)
    assert made._user_foreground == 1
    made._on_foreground(2)
    assert made._user_foreground == 2


# --- a glance ----------------------------------------------------------------

class _Seen:
    """A desktop as a glance sees it; a picture of a window that does not answer would never come."""

    name, mode = "seen", "hidden"

    def __init__(self, status="ready", titles=("", "Editor"), answering=True):
        self.status, self.titles, self.answering, self.asked = status, titles, answering, []

    def processes(self):
        return [{"pid": 1, "running": True, "exit_code": None}, {"pid": 2, "running": False, "exit_code": 0}]

    def windows(self):
        self.asked.append("windows")
        return [{"window": number, "title": title} for number, title in enumerate(self.titles, 7)]

    def answers(self, _window):
        return self.answering

    def capture(self, window):
        from PIL import Image

        from je_auto_control.utils.background_desktop._picture import DesktopCapture
        self.asked.append(("capture", window))
        assert self.answering
        return DesktopCapture(window, Image.new("RGB", (800, 400)), (0, 0, 800, 400), (0, 0, 800, 400), False)


def _glance(monkeypatch, desktop, **more):
    monkeypatch.setattr(sessions, "_sessions", {"seen": desktop})
    return sessions.background_glance("seen", **more)


def test_a_glance_shows_the_front_window_small(monkeypatch):
    import base64
    import io

    from PIL import Image
    seen = _glance(monkeypatch, _Seen(), width=100)
    assert (seen["status"], seen["title"], seen["windows"], seen["running"], seen["blank"]) == (
        "ready", "Editor", 2, 1, False)
    assert Image.open(io.BytesIO(base64.b64decode(seen["png_base64"]))).size == (100, 50)


@pytest.mark.parametrize("status", ["busy", "stuck"])
def test_a_glance_does_not_wait_behind_another_call(monkeypatch, status):
    desktop = _Seen(status)
    seen = _glance(monkeypatch, desktop)
    assert (seen["status"], seen["png_base64"], seen["windows"]) == (status, None, None)
    assert desktop.asked == []


def test_a_glance_takes_no_picture_of_a_window_that_does_not_answer(monkeypatch):
    desktop = _Seen(answering=False)
    seen = _glance(monkeypatch, desktop)
    assert (seen["status"], seen["title"], seen["png_base64"]) == ("stuck", "Editor", None)
    assert desktop.asked == ["windows"]


def test_a_glance_at_a_desktop_without_a_window_and_with_a_width_out_of_range(monkeypatch):
    seen = _glance(monkeypatch, _Seen(titles=()))
    assert (seen["status"], seen["windows"], seen["png_base64"]) == ("ready", 0, None)
    for width in (15, 1281, "240", True):
        with pytest.raises(BackgroundDesktopError, match="width is from 16 to 1280"):
            _glance(monkeypatch, _Seen(), width=width)


def test_a_session_says_whether_it_is_ready_busy_stuck_or_closed(worker):
    from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop
    desktop = BackgroundDesktop.__new__(BackgroundDesktop)
    desktop._closed, desktop._thread = False, worker
    assert desktop.status == "ready"
    release, running = threading.Event(), threading.Event()
    caller = threading.Thread(target=worker.call, args=(lambda: (running.set(), release.wait()),))
    caller.start()
    assert running.wait(5)
    assert desktop.status == "busy"
    release.set()
    caller.join(5)
    held = threading.Event()
    with pytest.raises(BackgroundDesktopTimeout):
        worker.call(held.wait, timeout=0.05)
    assert desktop.status == "stuck"
    held.set()
    desktop._closed = True
    assert desktop.status == "closed"
