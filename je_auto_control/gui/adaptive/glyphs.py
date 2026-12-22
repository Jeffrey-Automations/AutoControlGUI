"""Small line icons drawn in code, so the window ships no image files for them and they follow the theme."""
from typing import Callable, Dict

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

_Painter = Callable[[QPainter, float], None]


def _search(painter: QPainter, side: float) -> None:
    painter.drawEllipse(QRectF(side * 0.2, side * 0.2, side * 0.42, side * 0.42))
    painter.drawLine(QPointF(side * 0.57, side * 0.57), QPointF(side * 0.8, side * 0.8))


def _details(painter: QPainter, side: float) -> None:
    painter.drawRoundedRect(QRectF(side * 0.18, side * 0.22, side * 0.64, side * 0.56), side * 0.06, side * 0.06)
    painter.drawLine(QPointF(side * 0.58, side * 0.22), QPointF(side * 0.58, side * 0.78))


def _chevron_down(painter: QPainter, side: float) -> None:
    painter.drawPolyline([QPointF(side * 0.25, side * 0.38), QPointF(side * 0.5, side * 0.63),
                          QPointF(side * 0.75, side * 0.38)])


def _chevron_up(painter: QPainter, side: float) -> None:
    painter.drawPolyline([QPointF(side * 0.25, side * 0.62), QPointF(side * 0.5, side * 0.37),
                          QPointF(side * 0.75, side * 0.62)])


def _record(painter: QPainter, side: float) -> None:
    painter.drawEllipse(QPointF(side * 0.5, side * 0.5), side * 0.33, side * 0.33)
    painter.setBrush(painter.pen().color())
    painter.drawEllipse(QPointF(side * 0.5, side * 0.5), side * 0.12, side * 0.12)


def _blocks(painter: QPainter, side: float) -> None:
    for top in (0.18, 0.42, 0.66):
        painter.drawRoundedRect(QRectF(side * 0.18, side * top, side * 0.64, side * 0.15), side * 0.04, side * 0.04)


def _play(painter: QPainter, side: float) -> None:
    painter.drawPolygon([QPointF(side * 0.3, side * 0.2), QPointF(side * 0.78, side * 0.5),
                         QPointF(side * 0.3, side * 0.8)])


def _monitor(painter: QPainter, side: float) -> None:
    painter.drawRoundedRect(QRectF(side * 0.14, side * 0.2, side * 0.72, side * 0.46), side * 0.05, side * 0.05)
    painter.drawLine(QPointF(side * 0.5, side * 0.66), QPointF(side * 0.5, side * 0.82))
    painter.drawLine(QPointF(side * 0.34, side * 0.82), QPointF(side * 0.66, side * 0.82))


def _target(painter: QPainter, side: float) -> None:
    painter.drawEllipse(QPointF(side * 0.5, side * 0.5), side * 0.24, side * 0.24)
    for x1, y1, x2, y2 in ((0.5, 0.12, 0.5, 0.36), (0.5, 0.64, 0.5, 0.88),
                           (0.12, 0.5, 0.36, 0.5), (0.64, 0.5, 0.88, 0.5)):
        painter.drawLine(QPointF(side * x1, side * y1), QPointF(side * x2, side * y2))


def _clock(painter: QPainter, side: float) -> None:
    painter.drawEllipse(QPointF(side * 0.5, side * 0.5), side * 0.34, side * 0.34)
    painter.drawPolyline([QPointF(side * 0.5, side * 0.28), QPointF(side * 0.5, side * 0.52),
                          QPointF(side * 0.66, side * 0.6)])


def _agents(painter: QPainter, side: float) -> None:
    painter.drawLine(QPointF(side * 0.5, side * 0.34), QPointF(side * 0.28, side * 0.64))
    painter.drawLine(QPointF(side * 0.5, side * 0.34), QPointF(side * 0.72, side * 0.64))
    for x, y in ((0.5, 0.25), (0.24, 0.72), (0.76, 0.72)):
        painter.drawEllipse(QPointF(side * x, side * y), side * 0.1, side * 0.1)


def _check(painter: QPainter, side: float) -> None:
    painter.drawRoundedRect(QRectF(side * 0.18, side * 0.18, side * 0.64, side * 0.64), side * 0.08, side * 0.08)
    painter.drawPolyline([QPointF(side * 0.33, side * 0.52), QPointF(side * 0.46, side * 0.65),
                          QPointF(side * 0.68, side * 0.38)])


def _sliders(painter: QPainter, side: float) -> None:
    for y, x in ((0.28, 0.64), (0.5, 0.36), (0.72, 0.56)):
        painter.drawLine(QPointF(side * 0.16, side * y), QPointF(side * 0.84, side * y))
        painter.save()
        painter.setBrush(painter.pen().color())
        painter.drawEllipse(QPointF(side * x, side * y), side * 0.07, side * 0.07)
        painter.restore()


def _folder(painter: QPainter, side: float) -> None:
    painter.drawPolygon([QPointF(side * 0.15, side * 0.27), QPointF(side * 0.4, side * 0.27),
                         QPointF(side * 0.48, side * 0.37), QPointF(side * 0.85, side * 0.37),
                         QPointF(side * 0.85, side * 0.75), QPointF(side * 0.15, side * 0.75)])


GLYPHS: Dict[str, _Painter] = {
    "search": _search, "details": _details,
    "chevron_down": _chevron_down, "chevron_up": _chevron_up,
    "record": _record, "blocks": _blocks, "play": _play, "monitor": _monitor, "folder": _folder,
    "script": _record, "find": _target, "automate": _clock, "agents": _agents, "test": _check,
    "devices": _monitor, "settings": _sliders,
}


def glyph_pixmap(name: str, colour: str, side: int = 20, scale: float = 1.0) -> QPixmap:
    """The glyph ``name`` stroked in ``colour`` on a transparent ``side``-pixel square at ``scale``."""
    paint = GLYPHS[name]
    pixmap = QPixmap(round(side * scale), round(side * scale))
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    pen = QPen(QColor(colour), max(1.5, side / 12))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        paint(painter, float(side))
    finally:
        painter.end()
    return pixmap


def glyph_icon(name: str, colour: str, side: int = 20) -> QIcon:
    """An icon holding the glyph at 1x, 2x and 3x, which Qt picks by screen scale."""
    icon = QIcon()
    for scale in (1.0, 2.0, 3.0):
        icon.addPixmap(glyph_pixmap(name, colour, side, scale))
    return icon
