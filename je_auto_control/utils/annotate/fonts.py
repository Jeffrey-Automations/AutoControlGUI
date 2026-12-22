"""Find a font that can draw a text, for captions and labels in any script.

OpenCV's Hershey fonts draw every character outside ASCII as ``??``, and
Pillow's built-in font shows an empty box for Chinese, Japanese and Korean.
"""
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator, List, Sequence

# In order of preference; the first installed one that has every character is used.
_WINDOWS = ("msjh.ttc", "msyh.ttc", "YuGothM.ttc", "malgun.ttf", "segoeui.ttf", "seguisym.ttf")
_MACOS = ("PingFang.ttc", "Hiragino Sans GB.ttc", "AppleSDGothicNeo.ttc", "Supplemental/Arial Unicode.ttf",
          "Helvetica.ttc")
_LINUX = ("NotoSansCJK*Regular*", "NotoSansTC*", "NotoSansSC*", "wqy-*", "DroidSansFallback*", "NotoSans-Regular*",
          "DejaVuSans.ttf")


@lru_cache(maxsize=1)
def _installed() -> List[str]:
    """Paths of the candidate fonts present on this machine."""
    return list(_candidates())


def _candidates() -> Iterator[str]:
    if sys.platform == "win32":
        yield from _named([Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"], _WINDOWS)
    elif sys.platform == "darwin":
        yield from _named([Path("/System/Library/Fonts"), Path("/Library/Fonts")], _MACOS)
    else:
        folders = [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".local/share/fonts"]
        for name in _LINUX:
            for folder in folders:
                yield from sorted(str(path) for path in folder.rglob(name) if path.suffix in (".ttc", ".ttf", ".otf"))


def _named(folders: Sequence[Path], names: Sequence[str]) -> Iterator[str]:
    yield from (str(folder / name) for name in names for folder in folders if (folder / name).is_file())


def _covers(font: Any, text: str) -> bool:
    """Whether ``font`` has a glyph of its own for every visible character of ``text``."""
    missing = bytes(font.getmask(chr(0x10FFFF)))
    return all(bytes(font.getmask(char)) != missing for char in set(text) if not char.isspace())


def font_for(text: str, size: int) -> Any:
    """A Pillow font of ``size`` pixels that can draw ``text``; Pillow's own when none installed can."""
    from PIL import ImageFont
    if not text.isascii():
        for path in _installed():
            try:
                font = ImageFont.truetype(path, size)
                if _covers(font, text):
                    return font
            except (OSError, ValueError):
                continue                    # unreadable, or a format this Pillow does not take
    return ImageFont.load_default(size=size)


__all__ = ["font_for"]
