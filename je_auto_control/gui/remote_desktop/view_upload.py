"""Value-only legacy viewer uploads owned by the shared GUI task controller.

Cancelling the task -- the panel closing, or the session being dropped --
stops the transfer at its next chunk, and the host discards the part file.
"""
import functools
from concurrent.futures import CancelledError
from pathlib import Path
from typing import List, TypeVar

from PySide6.QtCore import QObject

from je_auto_control.gui.remote_desktop.view_lifetime import ViewLifetime
from je_auto_control.gui.tab_task_controller import CancellationToken, TaskHandle, task_controller
from je_auto_control.utils.remote_desktop.file_transfer import FileTransferError
from je_auto_control.utils.remote_desktop.viewer import RemoteDesktopViewer


_Owner = TypeVar("_Owner", bound=QObject)

def _send(viewer: RemoteDesktopViewer, source: str, dest: str,
          view: ViewLifetime[_Owner], token: CancellationToken) -> None:
    token.raise_if_cancelled()
    try:
        result = viewer.send_file(source, dest, on_progress=view.callback("_on_file_progress_main"),
                                  cancelled=functools.partial(_is_cancelled, token))
    except CancelledError:
        return                              # stopped mid-file; the host discarded what it had
    except (OSError, RuntimeError) as error:
        token.raise_if_cancelled()
        view.post("_on_file_complete_main", "", False, str(error), dest)
        return
    token.raise_if_cancelled()
    view.post("_on_file_complete_main", result.transfer_id, bool(result.success), result.error or "", dest)


def _is_cancelled(token: CancellationToken) -> bool:
    return token.cancelled


def upload_to_home(viewer: RemoteDesktopViewer, paths: List[str]) -> int:
    """Worker thread: send each file to the host's home directory; stops at the first failure."""
    for path in paths:
        result = viewer.send_file(path, "~/" + Path(path).name)
        if not result.success:
            raise FileTransferError(result.error or path)
    return len(paths)


def start_upload(owner: _Owner, viewer: RemoteDesktopViewer, source: str, dest: str,
                 view: ViewLifetime[_Owner]) -> TaskHandle:
    """Snapshot upload arguments; retiring the view does not disconnect its shared viewer."""
    return task_controller().submit(functools.partial(_send, viewer, source, dest, view), owner=owner)
