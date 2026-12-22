"""What became of a viewer's upload, as the host reports it.

A host that announces ``file_receipts`` in AUTH_OK answers every transfer whose
FILE_BEGIN asks for a ``receipt`` with a FILE_END of its own: ``ok`` once the
file is in place, else the reason. Viewers and hosts from before this ignore
both. Without it, a file the host had refused was reported as sent.
"""
import threading
from concurrent.futures import CancelledError
from typing import Any, Callable, Dict, Optional

from je_auto_control.utils.remote_desktop.file_transfer import (
    FileSendResult, FileTransferError, ProgressCallback, decode_end, new_transfer_id, send_file, stop_check,
)

_POLL_S = 0.25


class _Upload:
    """One transfer under way and, once it is known, how it ended."""

    def __init__(self) -> None:
        self.settled = threading.Event()
        self.error: Optional[str] = None
        self.sent = 0


class UploadReceipts:
    """Sends files and waits for the host to say that they arrived."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._waiting: Dict[str, _Upload] = {}

    def send(self, channel: Any, source_path: str, dest_path: str, *,
             on_progress: Optional[ProgressCallback], cancelled: Optional[Callable[[], bool]],
             connected: Callable[[], bool]) -> FileSendResult:
        """Send one file; ``success`` means that the host put it in place."""
        stopped = stop_check(cancelled)
        transfer_id, upload = new_transfer_id(), _Upload()

        def progress(identifier: str, done: int, total: int) -> None:
            upload.sent = done
            if on_progress is not None:
                on_progress(identifier, done, total)

        with self._lock:
            self._waiting[transfer_id] = upload
        try:
            try:
                result = send_file(channel, source_path, dest_path, on_progress=progress, transfer_id=transfer_id,
                                   cancelled=lambda: upload.settled.is_set() or stopped(), receipt=True)
            except CancelledError:
                if not upload.settled.is_set():
                    raise
                result = None                   # refused before all of it was sent
            if result is not None and not result.success:
                return result
            self._wait(upload, stopped, connected)
        finally:
            with self._lock:
                self._waiting.pop(transfer_id, None)
        return FileSendResult(transfer_id=transfer_id, success=upload.error is None, error=upload.error,
                              bytes_sent=upload.sent)

    @staticmethod
    def _wait(upload: _Upload, stopped: Callable[[], bool], connected: Callable[[], bool]) -> None:
        while not upload.settled.wait(_POLL_S):
            if stopped():
                raise CancelledError()
            if not connected():
                upload.error = "the connection ended before the host confirmed the file"
                return

    def settle(self, payload: bytes) -> bool:
        """Take a FILE_END from the host; ``False`` when it is not about an upload."""
        try:
            transfer_id, status, error = decode_end(payload)
        except FileTransferError:
            return False
        with self._lock:
            upload = self._waiting.get(transfer_id)
        if upload is None:
            return False
        if status != "ok":
            upload.error = error or "the host did not keep the file"
        upload.settled.set()
        return True


__all__ = ["UploadReceipts"]
