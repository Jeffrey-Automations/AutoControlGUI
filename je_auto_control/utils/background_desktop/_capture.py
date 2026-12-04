"""A picture of one window on a background desktop, through ``PrintWindow``.

A desktop the user is not looking at is not composed, so its windows have no
picture of their own to copy: the window is asked to paint itself into a
bitmap. A Win32, WinForms or Tk window does. Qt, Chromium and other windows
that paint through their own surface leave the bitmap blank there, which the
capture reports (``blank``) so the caller reads the window's controls instead.
The window's DC is never copied with ``BitBlt``: on a desktop that is not shown
it reads the user's real screen at that spot.
"""
import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from je_auto_control.utils.background_desktop import _win32
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

if sys.platform != "win32":
    raise ImportError("background desktops need Windows")

#: The largest window side captured; a bigger rectangle is not a real window.
MAX_SIDE = 16384


@dataclass(frozen=True)
class DesktopCapture:
    """One window's picture: ``image`` is a Pillow RGB image of the whole window, frame included."""

    window: int
    image: Any
    rect: Tuple[int, int, int, int]
    client_rect: Tuple[int, int, int, int]
    blank: bool

    def describe(self) -> Dict[str, Any]:
        """The capture's facts as JSON-friendly values (no pixels)."""
        return {"window": self.window, "width": self.rect[2], "height": self.rect[3], "rect": list(self.rect),
                "client_rect": list(self.client_rect), "blank": self.blank}


def _bgra_pixels(hwnd: int, width: int, height: int) -> bytes:
    """Ask the window to paint itself into a 32-bit top-down bitmap; its raw BGRA bytes."""
    api = _win32.api()
    window_dc = api.user32.GetWindowDC(hwnd)
    if not window_dc:
        raise BackgroundDesktopError(f"window {hwnd} has no device context")
    memory_dc = bitmap = old = None
    try:
        memory_dc = api.gdi32.CreateCompatibleDC(window_dc)
        bitmap = api.gdi32.CreateCompatibleBitmap(window_dc, width, height)
        if not memory_dc or not bitmap:
            raise BackgroundDesktopError("could not make a bitmap to capture into")
        old = api.gdi32.SelectObject(memory_dc, bitmap)
        if not api.user32.PrintWindow(hwnd, memory_dc, _win32.PW_RENDERFULLCONTENT):
            raise BackgroundDesktopError(f"window {hwnd} would not paint itself (PrintWindow failed)")
        header = _win32.BitmapInfoHeader(ctypes.sizeof(_win32.BitmapInfoHeader), width, -height, 1, 32,
                                         _win32.BI_RGB, 0, 0, 0, 0, 0)
        pixels = ctypes.create_string_buffer(width * height * 4)
        if api.gdi32.GetDIBits(memory_dc, bitmap, 0, height, pixels, ctypes.byref(header),
                               _win32.DIB_RGB_COLORS) != height:
            raise BackgroundDesktopError("could not read the captured bitmap")
        return pixels.raw
    finally:
        if old:
            api.gdi32.SelectObject(memory_dc, old)
        if bitmap:
            api.gdi32.DeleteObject(bitmap)
        if memory_dc:
            api.gdi32.DeleteDC(memory_dc)
        api.user32.ReleaseDC(hwnd, window_dc)


def _client_rect(hwnd: int, left: int, top: int) -> Tuple[int, int, int, int]:
    """The window's client area inside its picture: (x, y, width, height)."""
    user32 = _win32.api().user32
    rect, corner = wintypes.RECT(), wintypes.POINT(0, 0)
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    user32.ClientToScreen(hwnd, ctypes.byref(corner))
    return corner.x - left, corner.y - top, rect.right, rect.bottom


def is_blank(image: Any, client_rect: Tuple[int, int, int, int]) -> bool:
    """Whether a window's client area is a single colour, as a window that did not paint for ``PrintWindow`` is."""
    x, y, width, height = client_rect
    if width <= 0 or height <= 0:
        return True
    extrema: List[Tuple[int, int]] = image.crop((x, y, x + width, y + height)).getextrema()
    return all(low == high for low, high in extrema)


def capture_window(hwnd: int) -> DesktopCapture:
    """Capture one window of the desktop this thread is attached to."""
    from PIL import Image
    rect = wintypes.RECT()
    if not _win32.api().user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise BackgroundDesktopError(f"window {hwnd} is gone")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE):
        raise BackgroundDesktopError(f"window {hwnd} is {width}x{height}, which cannot be captured")
    image = Image.frombytes("RGB", (width, height), _bgra_pixels(hwnd, width, height), "raw", "BGRX")
    client = _client_rect(hwnd, rect.left, rect.top)
    return DesktopCapture(window=hwnd, image=image, rect=(rect.left, rect.top, width, height),
                          client_rect=client, blank=is_blank(image, client))
