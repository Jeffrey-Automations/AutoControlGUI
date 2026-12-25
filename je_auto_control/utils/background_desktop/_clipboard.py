"""What is on the Windows clipboard, taken off whole and put back: every desktop shares it with the user.

A clipboard belongs to a window station, not to a desktop, so whatever a program on a background desktop
copies replaces what the user copied. Two things follow. A turn with the clipboard
(:mod:`._clipboard_turn`) takes off everything the user has on it first, and refuses, touching nothing,
when a part of it could not be put back. And :class:`ClipboardWatch` notices a program that filled the
clipboard on its own, so the result of the action that led to it can say so.
"""
import ctypes
import sys
import time
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple

from je_auto_control.utils.background_desktop.errors import BackgroundDesktopClipboard

if sys.platform != "win32":
    raise ImportError("only on Windows do background desktops share the user's clipboard")

CF_BITMAP, CF_METAFILEPICT, CF_PALETTE, CF_ENHMETAFILE = 2, 3, 9, 14
CF_TEXT, CF_OEMTEXT, CF_DIB, CF_UNICODETEXT, CF_HDROP, CF_DIBV5 = 1, 7, 8, 13, 15, 17
#: Formats Windows makes itself out of another one that is there, so only that other one is kept.
_REMADE = {CF_TEXT: (CF_UNICODETEXT,), CF_OEMTEXT: (CF_UNICODETEXT,), CF_BITMAP: (CF_DIB, CF_DIBV5),
           CF_PALETTE: (CF_DIB, CF_DIBV5), CF_METAFILEPICT: (CF_ENHMETAFILE,)}
#: Formats whose data is something else than a block of memory: display formats, private ones, GDI objects.
_HANDLES = (range(0x80, 0x90), range(0x200, 0x300), range(0x300, 0x400))
_REGISTERED = 0xC000
#: File contents are handed over one by one by the program that offers them; copied files are named as well.
_FILE_CONTENTS = "FileContents"
#: Tells clipboard histories and the cloud clipboard to leave what is on the clipboard alone.
_UNWATCHED = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory",
              "CanUploadToCloudClipboard")
#: The most that is taken off and put back; a picture of a 4K screen takes about 70 MB.
MAX_SAVED_BYTES = 256 * 1024 * 1024
_ANSWER_WAIT_MS = 500
_SMTO_ABORTIFHUNG = 0x0002
#: How long to wait for a program that has the clipboard open; one holds it a few milliseconds.
OPEN_WAIT_S = 5.0
_GMEM_MOVEABLE = 0x0002


@dataclass(frozen=True)
class Saved:
    """What was on the clipboard: each format's bytes, and the formats nobody could have read."""

    formats: Tuple[Tuple[int, bytes], ...]
    left_out: Tuple[str, ...]


class ClipboardApi:
    """The clipboard's Win32 calls, declared once for whoever takes a turn with it."""

    def __init__(self) -> None:
        from je_auto_control.utils.clipboard.win32_clipboard_api import clipboard_api
        self.user32, self.kernel32 = clipboard_api()
        self.gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        for name in ("GetClipboardOwner", "GetOpenClipboardWindow"):
            function = getattr(self.user32, name)
            function.argtypes, function.restype = [], wintypes.HWND
        self.user32.GetClipboardSequenceNumber.argtypes = []
        self.user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                                    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
        self.user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        self.gdi32.GetEnhMetaFileBits.argtypes = [wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p]
        self.gdi32.GetEnhMetaFileBits.restype = wintypes.UINT
        self.gdi32.SetEnhMetaFileBits.argtypes = [wintypes.UINT, ctypes.c_char_p]
        self.gdi32.SetEnhMetaFileBits.restype = wintypes.HANDLE
        self.gdi32.DeleteEnhMetaFile.argtypes = [wintypes.HANDLE]
        self.gdi32.DeleteEnhMetaFile.restype = wintypes.BOOL

    def sequence(self) -> int:
        """A number Windows raises whenever what is on the clipboard changes."""
        return int(self.user32.GetClipboardSequenceNumber())

    def owner(self) -> Tuple[Optional[int], int]:
        """The window that filled the clipboard and its process; ``(None, 0)`` when nobody said who did."""
        window = self.user32.GetClipboardOwner()
        return window, self.process_of(window)

    def process_of(self, window: Optional[int]) -> int:
        """The process a window belongs to, 0 for none."""
        pid = wintypes.DWORD()
        if window:
            self.user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return int(pid.value)

    def owner_answers(self) -> bool:
        """Whether the program that filled the clipboard would hand over what it has only promised."""
        window, _pid = self.owner()
        if not window:
            return True
        result = ctypes.c_size_t()
        return bool(self.user32.SendMessageTimeoutW(window, 0, 0, 0, _SMTO_ABORTIFHUNG, _ANSWER_WAIT_MS,
                                                    ctypes.byref(result)))

    # --- what is below runs with the clipboard open ------------------------------

    def offered(self) -> List[int]:
        """Every format on the open clipboard, those the program put there before those Windows adds."""
        formats: List[int] = []
        last = self.user32.EnumClipboardFormats(0)
        while last:
            formats.append(int(last))
            last = self.user32.EnumClipboardFormats(last)
        return formats

    def name(self, number: int) -> str:
        """A registered format's name; a standard one's number."""
        text = ctypes.create_unicode_buffer(256)
        if number >= _REGISTERED and self.user32.GetClipboardFormatNameW(number, text, len(text)):
            return text.value
        return f"format {number}"

    def read(self, number: int) -> Optional[bytes]:
        """One format's bytes off the open clipboard; ``None`` when it cannot be had."""
        handle = self.user32.GetClipboardData(number)
        if not handle:
            return None
        if number == CF_ENHMETAFILE:
            size = self.gdi32.GetEnhMetaFileBits(handle, 0, None)
            bits = ctypes.create_string_buffer(size)
            return bits.raw if size and self.gdi32.GetEnhMetaFileBits(handle, size, bits) else None
        pointer = self.kernel32.GlobalLock(handle)
        if not pointer:
            return None
        try:
            return ctypes.string_at(pointer, self.kernel32.GlobalSize(handle))
        finally:
            self.kernel32.GlobalUnlock(handle)

    def write(self, number: int, payload: bytes) -> bool:
        """Put one format on the open clipboard, which then owns its memory."""
        if number == CF_ENHMETAFILE:
            handle, free = self.gdi32.SetEnhMetaFileBits(len(payload), payload), self.gdi32.DeleteEnhMetaFile
        else:
            handle, free = self._block(payload), self.kernel32.GlobalFree
        if handle and self.user32.SetClipboardData(number, handle):
            return True
        if handle:
            free(handle)
        return False

    def promise(self, number: int) -> None:
        """Offer a format on the open clipboard whose data its owner's window is asked for when it is read."""
        self.user32.SetClipboardData(number, None)

    def _block(self, payload: bytes) -> Any:
        from je_auto_control.utils.clipboard.win32_clipboard_api import fill_global
        handle = self.kernel32.GlobalAlloc(_GMEM_MOVEABLE, max(1, len(payload)))
        if handle:
            fill_global(self.kernel32, handle, payload)
        return handle

    def leave_out_of_histories(self) -> None:
        """Mark what is now on the open clipboard as nothing a clipboard history should keep or upload."""
        for name in _UNWATCHED:
            self.write(self.user32.RegisterClipboardFormatW(name), bytes(4))


@contextmanager
def opened(api: ClipboardApi, window: Optional[int] = None, wait_s: float = OPEN_WAIT_S) -> Iterator[None]:
    """Hold the clipboard open, in ``window``'s name when it is to own what is put there."""
    deadline = time.monotonic() + wait_s
    while not api.user32.OpenClipboard(window):
        if time.monotonic() >= deadline:
            raise BackgroundDesktopClipboard(f"another program has held the clipboard open for {wait_s:g} s")
        time.sleep(0.01)
    try:
        yield
    finally:
        api.user32.CloseClipboard()


def _refused(number: int, name: str, offered: Set[int]) -> bool:
    """Whether a format could not be put back: its data is no block of memory, or is handed over in parts."""
    return any(number in handles for handles in _HANDLES) or (name == _FILE_CONTENTS and CF_HDROP not in offered)


def _kept(api: ClipboardApi, offered: List[int]) -> List[int]:
    """The formats to take off; raises when one of the others could not be put back."""
    present = set(offered)
    kept = []
    for number in offered:
        name = api.name(number)
        if _refused(number, name, present) or (number in (CF_BITMAP, CF_METAFILEPICT, CF_PALETTE)
                                               and not present.intersection(_REMADE[number])):
            raise BackgroundDesktopClipboard(
                f"the clipboard holds something that could not be put back afterwards ({name}), so it was left alone")
        if not present.intersection(_REMADE.get(number, ())) and name != _FILE_CONTENTS:
            kept.append(number)
    return kept


def take_off(api: ClipboardApi) -> Saved:
    """Everything on the open clipboard, or :class:`BackgroundDesktopClipboard` when it could not be put back.

    Reading a format its program has only promised makes the program hand it over, as any paste would.
    One it then does not hand over could not have been pasted either; it is named in ``left_out``.
    """
    formats: List[Tuple[int, bytes]] = []
    left_out: List[str] = []
    total = 0
    for number in _kept(api, api.offered()):
        data = api.read(number)
        if data is None:
            left_out.append(api.name(number))
            continue
        total += len(data)
        if total > MAX_SAVED_BYTES:
            raise BackgroundDesktopClipboard(
                f"the clipboard holds more than {MAX_SAVED_BYTES // (1024 * 1024)} MB, too much to put back "
                "afterwards, so it was left alone")
        formats.append((number, data))
    return Saved(tuple(formats), tuple(left_out))


def put_back(api: ClipboardApi, saved: Saved) -> List[str]:
    """Fill the open clipboard with what was taken off it; the names of formats Windows did not take back."""
    api.user32.EmptyClipboard()
    failed = [api.name(number) for number, data in saved.formats if not api.write(number, data)]
    if saved.formats:
        api.leave_out_of_histories()        # the user's copy is in their history already
    return failed


class ClipboardWatch:
    """Notices when a desktop's own program fills the clipboard the user shares with it."""

    def __init__(self, ours: Callable[[int], bool]) -> None:
        self._ours = ours
        self._api = ClipboardApi()
        self._seen = self._api.sequence()

    def seen(self) -> None:
        """Forget every change so far: a turn with the clipboard has dealt with it."""
        self._seen = self._api.sequence()

    def note(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """``result``, with ``clipboard_replaced`` when one of the desktop's programs has filled the clipboard
        since the last look: the user's own copy is gone then."""
        now = self._api.sequence()
        if now == self._seen:
            return result
        self._seen = now
        return {**result, "clipboard_replaced": True} if self._ours(self._api.owner()[1]) else result


__all__ = ["ClipboardApi", "ClipboardWatch", "MAX_SAVED_BYTES", "Saved", "opened", "put_back", "take_off"]
