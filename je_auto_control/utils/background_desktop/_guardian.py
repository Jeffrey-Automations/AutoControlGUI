"""Ends what a Linux background desktop started when the process that opened it dies without closing it.

Windows holds a session's programs in a job that dies with its owner. Linux has nothing like it: Xvfb and
each program lead process groups of their own, so they outlive a killed owner. This file is therefore also
run as a script, a small process of its own that a session tells what it has started, one line each, over a
pipe. While the owner lives the pipe stays open; when the owner ends the pipe does too, and whatever was
not taken back is ended and deleted.

Lines: ``+ <pid>`` a process group to end, ``- <pid>`` one that has ended, ``f <folder>`` a folder to
delete, ``x`` the session closed by itself.
"""
import os
import shutil
import signal
import subprocess  # nosec B404  # reason: starts this very file with the running interpreter
import sys
import time
from typing import Any, Dict, Iterable, List, Set

_ENDING_S = 2.0


def _started(pid: int) -> str:
    """When a process started, in the kernel's ticks; empty when there is none by that number."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as handle:
            return handle.read().rpartition(")")[2].split()[19]
    except (OSError, IndexError):
        return ""


def _signal_groups(groups: Dict[int, str], sig: int) -> None:
    for group, started in groups.items():
        now = _started(group)
        if now and now != started:                      # the number belongs to somebody else by now
            continue
        try:
            os.killpg(group, sig)  # type: ignore[attr-defined,unused-ignore]  # reason: runs on Linux alone
        except (ProcessLookupError, PermissionError):
            continue


def watch(lines: Iterable[str]) -> int:
    """Keep account of a session until its pipe ends, then end and delete what is left of it."""
    groups: Dict[int, str] = {}
    folders: Set[str] = set()
    for line in lines:
        word, _, rest = line.rstrip("\n").partition(" ")
        if word == "+":
            groups[int(rest)] = _started(int(rest))
        elif word == "-":
            groups.pop(int(rest), None)
        elif word == "f":
            folders.add(rest)
        elif word == "x":
            return 0
    _signal_groups(groups, signal.SIGTERM)
    time.sleep(_ENDING_S)
    _signal_groups(groups, getattr(signal, "SIGKILL", signal.SIGTERM))
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)
    return 0


class Guardian:
    """The owner's side: tells the watching process what a session has started."""

    def __init__(self) -> None:
        self._process: Any = None
        if getattr(sys, "frozen", False) or not sys.executable:
            return                                      # there is no interpreter to run this file with
        try:
            self._process = subprocess.Popen(  # nosec B603  # reason: a fixed argv, no shell
                [sys.executable, "-I", "-S", os.path.abspath(__file__)], stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            self._process = None

    def _tell(self, line: str) -> None:
        if self._process is None:
            return
        try:
            self._process.stdin.write(f"{line}\n".encode("utf-8"))
            self._process.stdin.flush()
        except (OSError, ValueError):                   # it is gone: the session goes on without it
            self._process = None

    def started(self, group: int) -> None:
        """A process group the session started."""
        self._tell(f"+ {group}")

    def ended(self, group: int) -> None:
        """A process group the session has ended itself."""
        self._tell(f"- {group}")

    def folder(self, path: str) -> None:
        """A folder the session deletes when it closes."""
        self._tell(f"f {path}")

    def close(self) -> None:
        """The session closed by itself: there is nothing left to do."""
        self._tell("x")
        process, self._process = self._process, None
        if process is None:
            return
        process.stdin.close()
        try:
            process.wait(_ENDING_S)
        except subprocess.TimeoutExpired:
            process.kill()


def main(_argv: List[str]) -> int:
    """Run as a script by :class:`Guardian`."""
    return watch(sys.stdin)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
