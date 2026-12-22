from typing import Tuple

from je_auto_control.utils.exception.exception_tags import linux_import_error_message
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.platform_id import is_x11_unix

# === 平台檢查 Platform Check ===
# 僅允許在 Linux 環境執行，否則拋出例外
# Not "is this Linux" but "is this an X11 unix": a FreeBSD, OpenBSD or
# NetBSD desktop runs the same X server and the same python-Xlib, and
# nothing below is Linux-specific.
if not is_x11_unix():
    raise AutoControlException(linux_import_error_message)

from Xlib import X
from je_auto_control.linux_with_x11.core.utils.x11_linux_display import get_display


def _decode_pixel(data: bytes, depth: int = 24) -> Tuple[int, int, int]:
    """Decode a little-endian TrueColor pixel buffer into ``(R, G, B)``.

    Supports 24/32-bit BGR(X) buffers as well as 16-bit RGB565 and 15-bit RGB555
    visuals. The depth decides, not the length: a server pads every scanline
    to 32 bits, so one 16-bit pixel arrives as four bytes.

    :param data: raw ZPixmap bytes, any scanline padding included
    :param depth: visual bit depth (defaults to 24)
    :return: (R, G, B)
    """
    if depth not in (15, 16) and len(data) >= 3:
        return data[2], data[1], data[0]
    if len(data) >= 2:
        value = int.from_bytes(data[:2], "little")
        if depth == 15:
            return (((value >> 10) & 0x1F) * 255 // 31,
                    ((value >> 5) & 0x1F) * 255 // 31,
                    (value & 0x1F) * 255 // 31)
        return (((value >> 11) & 0x1F) * 255 // 31,
                ((value >> 5) & 0x3F) * 255 // 63,
                (value & 0x1F) * 255 // 31)
    raise AutoControlException(f"unsupported X11 pixel buffer length: {len(data)}")


def size() -> Tuple[int, int]:
    """
    Get screen size
    取得螢幕大小 (寬度, 高度)

    :return: (width, height) 螢幕寬度與高度
    """
    display = get_display()
    return display.screen().width_in_pixels, display.screen().height_in_pixels


def get_pixel(x: int, y: int) -> Tuple[int, int, int]:
    """
    Get RGB value of pixel at given coordinates
    取得指定座標的像素 RGB 值

    名稱需與 wrapper 呼叫的 ``screen.get_pixel`` 一致。
    Named to match the backend contract the wrapper calls
    (``screen.get_pixel``), as the windows / osx backends do.

    :param x: X coordinate X 座標
    :param y: Y coordinate Y 座標
    :return: (R, G, B) 三原色值
    """
    # 建立 root window 物件 Create root window object
    display = get_display()
    screen = display.screen()
    root = screen.root
    raw = root.get_image(x, y, 1, 1, X.ZPixmap, 0xffffffff)
    depth = int(getattr(raw, "depth", getattr(screen, "root_depth", 24)) or 24)

    # raw.data 是 little-endian BGR(X) 或 16/15-bit 位元組，需轉成 RGB
    return _decode_pixel(raw.data, depth=depth)
