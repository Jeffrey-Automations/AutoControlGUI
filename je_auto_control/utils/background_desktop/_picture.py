"""A window's picture as every platform returns it, and whether it shows anything."""
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple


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


def is_blank(image: Any, client_rect: Tuple[int, int, int, int]) -> bool:
    """Whether a window's client area is a single colour, as a window that did not paint is."""
    x, y, width, height = client_rect
    if width <= 0 or height <= 0:
        return True
    extrema: List[Tuple[int, int]] = image.crop((x, y, x + width, y + height)).getextrema()
    return all(low == high for low, high in extrema)
