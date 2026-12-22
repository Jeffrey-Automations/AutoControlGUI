"""A private executor that knows the commands and macros of the one it runs for.

A parallel branch, a device-matrix run, a resumable run and a traced run each
get an executor of their own, so their variables stay apart. Only the parallel
branch also got the commands a program had added and the macros it had
defined; in the others such a command was unknown.
"""
from typing import TYPE_CHECKING, Any, Callable, Mapping, Optional

if TYPE_CHECKING:
    from je_auto_control.utils.executor.action_executor import Executor


def child_executor(commands: Optional[Mapping[str, Callable[..., Any]]] = None,
                   macros: Optional[Mapping[str, Any]] = None) -> "Executor":
    """Return a new executor with ``commands`` and ``macros``, by default those of the running one.

    The stock commands stay the new executor's own: ``AC_execute_action`` is
    bound to its executor, and the parent's would run a nested list against
    the parent's variables.
    """
    from je_auto_control.utils.executor.action_executor import Executor, _running_executor
    parent = _running_executor()
    child = Executor()
    for name, handler in dict(parent.event_dict if commands is None else commands).items():
        child.event_dict.setdefault(name, handler)
    child.macros.update(parent.macros if macros is None else macros)
    return child
