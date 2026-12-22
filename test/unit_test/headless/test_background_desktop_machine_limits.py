"""What background desktops share on one machine, and what is left when their owner is killed.

The number of desktops open at once is counted across processes with lock files the system lets go of by
itself; a second interpreter stands in for the other process. Profiles and, on Linux, whole programs that a
killed owner leaves are cleared away by others.
"""
import os
import subprocess  # nosec B404  # reason: starts this interpreter on literal scripts
import sys
import time

import pytest

from je_auto_control.utils.background_desktop import BackgroundDesktop, BackgroundDesktopBusy, BackgroundDesktopError
from je_auto_control.utils.background_desktop import _folders, _guardian, _slots


@pytest.fixture(autouse=True)
def places(monkeypatch, tmp_path):
    monkeypatch.setattr(_slots, "_folder", lambda: tmp_path / "places")
    monkeypatch.delenv(_slots.LIMIT_VARIABLE, raising=False)
    return tmp_path / "places"


def _until(met, seconds=10.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if met():
            return True
        time.sleep(0.02)
    return False


# --- how many at once ---------------------------------------------------------

def test_no_more_desktops_than_the_machine_allows_and_a_closed_one_makes_room(monkeypatch):
    monkeypatch.setenv(_slots.LIMIT_VARIABLE, "2")
    first, second = _slots.require_slot(), _slots.require_slot()
    assert not _slots.slot_free()
    with pytest.raises(BackgroundDesktopBusy, match="2 background desktops are open on this machine"):
        _slots.require_slot()
    first.release()
    first.release()
    assert _slots.slot_free()
    third = _slots.require_slot()
    second.release()
    third.release()


def test_another_process_counts_and_gives_its_place_back_when_it_is_killed(monkeypatch, places):
    monkeypatch.setenv(_slots.LIMIT_VARIABLE, "1")
    script = ("import sys, pathlib, time\n"
              "from je_auto_control.utils.background_desktop import _slots\n"
              "_slots._folder = lambda: pathlib.Path(sys.argv[1])\n"
              "slot = _slots.require_slot()\nprint('held', flush=True)\ntime.sleep(60)\n")
    other = subprocess.Popen([sys.executable, "-c", script, str(places)],  # nosec B603  # reason: literal argv
                             stdout=subprocess.PIPE, text=True)
    try:
        assert other.stdout.readline().strip() == "held"
        assert not _slots.slot_free()
    finally:
        other.kill()
        other.wait(10)
        other.stdout.close()
    assert _until(_slots.slot_free)


@pytest.mark.parametrize("value", ["0", "65", "many", "-1", "2.5"])
def test_a_limit_that_is_no_number_in_range_is_refused(monkeypatch, value):
    monkeypatch.setenv(_slots.LIMIT_VARIABLE, value)
    with pytest.raises(BackgroundDesktopError, match="is a number from 1 to 64"):
        _slots.machine_limit()


def test_a_folder_that_cannot_be_used_counts_nothing_and_stops_nothing(monkeypatch, tmp_path):
    blocked = tmp_path / "a-file"
    blocked.write_text("", encoding="utf-8")
    monkeypatch.setattr(_slots, "_folder", lambda: blocked)
    _slots.require_slot().release()


@pytest.mark.skipif(sys.platform != "win32", reason="opens a real hidden desktop")
def test_a_desktop_holds_a_place_until_it_closes_and_a_failed_one_holds_none(monkeypatch):
    monkeypatch.setenv(_slots.LIMIT_VARIABLE, "1")
    desktop = BackgroundDesktop()
    try:
        with pytest.raises(BackgroundDesktopBusy):
            BackgroundDesktop()
    finally:
        desktop.close()
    assert _slots.slot_free()

    def refuses(_desktop):
        raise BackgroundDesktopError("no desktop today")
    monkeypatch.setattr(BackgroundDesktop, "_open_place", refuses)
    with pytest.raises(BackgroundDesktopError, match="no desktop today"):
        BackgroundDesktop()
    assert _slots.slot_free()


# --- what a killed owner leaves ------------------------------------------------

def test_a_dead_owners_folders_are_deleted_and_a_living_ones_kept(monkeypatch, tmp_path):
    gone = subprocess.Popen([sys.executable, "-c", ""])  # nosec B603  # reason: literal argv
    gone.wait(30)
    dead = tmp_path / f"autocontrol-chromium-{gone.pid}-x"
    alive = tmp_path / f"autocontrol-chromium-{os.getpid()}-y"
    page = tmp_path / f"autocontrol-state-{gone.pid}-z"
    strange = tmp_path / "autocontrol-chromium-named-by-someone"
    for folder in (dead, alive, page, strange):
        (folder / "Default").mkdir(parents=True)
    monkeypatch.setattr(_folders, "process_running", lambda pid: pid != gone.pid)
    _folders._sweep(str(tmp_path))
    assert not dead.exists() and not page.exists()
    assert alive.exists() and strange.exists()


def test_a_process_is_told_running_from_ended():
    assert _folders.process_running(os.getpid())
    # its handle is still held here, so the number cannot be anybody else's yet
    with subprocess.Popen([sys.executable, "-c", ""]) as ended:  # nosec B603  # reason: literal argv
        ended.wait(30)
        assert not _folders.process_running(ended.pid)


def test_a_session_that_closed_by_itself_leaves_the_guardian_nothing_to_do(monkeypatch, tmp_path):
    monkeypatch.setattr(_guardian, "_signal_groups", lambda *_: pytest.fail("nothing may be ended"))
    folder = tmp_path / "kept"
    folder.mkdir()
    assert _guardian.watch([f"f {folder}\n", "+ 1\n", "x\n"]) == 0
    assert folder.exists()


def test_a_pipe_that_ends_ends_what_was_started_and_not_taken_back(monkeypatch, tmp_path):
    ended = []
    monkeypatch.setattr(_guardian, "_signal_groups", lambda groups, sig: ended.append((sorted(groups), sig)))
    monkeypatch.setattr(_guardian, "_ENDING_S", 0)
    folder = tmp_path / "with space"
    folder.mkdir()
    assert _guardian.watch(["+ 11\n", "+ 12\n", "- 11\n", f"f {folder}\n"]) == 0
    assert [groups for groups, _sig in ended] == [[12], [12]]
    assert not folder.exists()


@pytest.mark.skipif(sys.platform != "linux", reason="process groups and /proc")
def test_a_killed_owners_programs_are_ended_on_linux(tmp_path):
    folder = tmp_path / "display"
    folder.mkdir()
    script = ("import subprocess, sys, time\n"
              "from je_auto_control.utils.background_desktop._guardian import Guardian\n"
              "guardian = Guardian()\n"
              "program = subprocess.Popen(['sleep', '60'], start_new_session=True)\n"
              "guardian.started(program.pid)\nguardian.folder(sys.argv[1])\n"
              "print(program.pid, flush=True)\ntime.sleep(60)\n")
    owner = subprocess.Popen([sys.executable, "-c", script, str(folder)],  # nosec B603  # reason: literal argv
                             stdout=subprocess.PIPE, text=True)
    try:
        program = int(owner.stdout.readline())
        assert os.path.exists(f"/proc/{program}")
    finally:
        owner.kill()
        owner.wait(10)
        owner.stdout.close()

    def gone():
        try:
            with open(f"/proc/{program}/stat", encoding="utf-8") as handle:
                return handle.read().rpartition(")")[2].split()[0] == "Z"     # nobody here to reap it
        except OSError:
            return True
    assert _until(gone)
    assert _until(lambda: not folder.exists())
