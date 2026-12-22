"""Connect a remote-desktop viewer without holding the GUI thread.

``viewer.connect(timeout=5.0)`` in a button slot froze the window for the TCP
connect, then the TLS / WebSocket upgrade, then the auth exchange -- each
bounded at five seconds, so ten to fifteen against a host that accepts and
says nothing, and a minute more while the host asks its user. The legacy
viewer panel and the Quick Connect screen both connect through here instead:
the viewer is built on the GUI thread, connected on a task-controller worker,
and handed back on the GUI thread.
"""
import functools
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject

from je_auto_control.gui._slow_op import hold_failed_stop
from je_auto_control.gui._weak_call import weak_slot
from je_auto_control.gui.tab_task_controller import CancellationToken, TaskHandle, task_controller
from je_auto_control.utils.logging.logging_instance import autocontrol_logger
from je_auto_control.utils.rbac.deferred import DeferredAuthorization

#: Seconds the backend gets for each step of the connect; the host's user has a minute on top.
CONNECT_TIMEOUT_S = 5.0


def _disconnect_quietly(viewer: Any) -> None:
    """Close a viewer nobody will use; safe on one that never connected, and twice."""
    try:
        viewer.disconnect()
    except (OSError, RuntimeError) as error:
        autocontrol_logger.debug("dropping an unused viewer: %r", error)


def _give_up(viewer: Any) -> None:
    """End a connect that waits for the host's user."""
    viewer.cancel_connect()


def _connect(viewer: Any, timeout_s: float, before: Optional[Callable[[], Any]],
             prepare: Optional[Callable[[], Any]], authority: DeferredAuthorization,
             token: CancellationToken) -> Any:
    """Worker thread: run ``before`` (always), then ``prepare``, then connect ``viewer`` and return it."""
    if before is not None:
        # The previous session's shutdown: it lets go of its seat before this
        # one connects, and it runs even when the connect was cancelled.
        try:
            before()
        except (OSError, RuntimeError) as error:
            # Kept for a retry from Diagnostics: the old session may still hold its socket.
            hold_failed_stop(before, error, authority)
    # A cancelled attempt runs out the timeout of the step it is in, except
    # that the wait for the host's user ends at once; the viewer it produced
    # is disconnected by the task's ``discard``.
    token.on_cancel(functools.partial(_give_up, viewer))
    token.raise_if_cancelled()
    if prepare is not None:
        prepare()                   # the TLS context's CA load; what it raises is the connect's error
        token.raise_if_cancelled()
    viewer.connect(timeout=token.remaining(timeout_s))
    return viewer


def connect_viewer(owner: QObject, viewer: Any, *,
                   on_connected: Callable[[Any], None],
                   on_failed: Callable[[Exception], None],
                   timeout_s: float = CONNECT_TIMEOUT_S,
                   before: Optional[Callable[[], Any]] = None,
                   prepare: Optional[Callable[[], Any]] = None) -> TaskHandle:
    """Run ``viewer.connect`` off the GUI thread for ``owner``; return the task.

    ``on_connected(viewer)`` or ``on_failed(error)`` runs on the GUI thread,
    and only while ``owner`` exists; both are held weakly, so pass methods of
    the panel (or a ``functools.partial`` of one), never a closure over it.
    Cancelling the task, or destroying ``owner``, disconnects a viewer that
    connects anyway. ``before`` -- typically the shutdown of the session this
    one replaces, from ``registry.detach``
    -- runs on the same worker first, so it does not hold the GUI thread.
    ``prepare`` runs there next, before the connect: loading the CA store into
    the viewer's TLS context (``_helpers.trust_loader``), which reads files.
    """
    handle = task_controller().submit(functools.partial(_connect, viewer, timeout_s, before, prepare,
                                                        DeferredAuthorization.capture()),
                                      owner=owner, discard=_disconnect_quietly)
    handle.result.connect(weak_slot(on_connected))
    handle.error.connect(weak_slot(on_failed))
    return handle


__all__ = ["CONNECT_TIMEOUT_S", "connect_viewer"]
