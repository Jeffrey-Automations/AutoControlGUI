"""Qt scene that paints a :func:`layout_steps` output as a node graph."""
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QEvent, QObject, QRectF, Signal
from PySide6.QtGui import QFont, QGuiApplication, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (
    QGraphicsItem, QGraphicsPathItem, QGraphicsRectItem, QGraphicsScene,
    QGraphicsSceneMouseEvent, QGraphicsSimpleTextItem,
)

from je_auto_control.gui.flow_editor.layout import (
    FlowEdge, FlowLayout, FlowNodePosition, NODE_HEIGHT, NODE_WIDTH,
    layout_steps,
)
from je_auto_control.gui.script_builder.step_model import Step


_ROLE = QPalette.ColorRole


class FlowNodeItem(QGraphicsRectItem):
    """One painted command rectangle. Stores the originating step path."""

    def __init__(self, position: FlowNodePosition,
                 on_clicked: Callable[[Tuple[Any, ...]], None]) -> None:
        super().__init__(QRectF(position.x, position.y,
                                  position.width, position.height))
        self._path = position.path
        self._on_clicked = on_clicked
        self._labels: List[QGraphicsSimpleTextItem] = []
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        self._build_label(position)
        self.recolour(QGuiApplication.palette())

    @property
    def step_path(self) -> Tuple[Any, ...]:
        return self._path

    def recolour(self, palette: QPalette) -> None:
        """Take the theme's colours; a selected node is filled with the accent."""
        chosen = self.isSelected()
        self.setBrush(palette.color(_ROLE.Highlight if chosen else _ROLE.Button))
        self.setPen(QPen(palette.color(_ROLE.Highlight), 1.5))
        for label in self._labels:
            label.setBrush(palette.color(_ROLE.HighlightedText if chosen else _ROLE.ButtonText))

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange,  # noqa: N802  # reason: Qt override
                   value: Any) -> Any:
        """Show a changed selection."""
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            self.recolour(QGuiApplication.palette())
        return super().itemChange(change, value)

    def _build_label(self, position: FlowNodePosition) -> None:
        command = QGraphicsSimpleTextItem(position.command, self)
        self._labels.append(command)
        font = QFont()
        font.setBold(True)
        command.setFont(font)
        command.setPos(position.x + 8, position.y + 8)

        # Strip the command prefix from the label to avoid duplication.
        label = position.label
        if label.startswith(position.command):
            label = label[len(position.command):].strip()
        if label:
            detail = QGraphicsSimpleTextItem(label, self)
            self._labels.append(detail)
            detail.setPos(position.x + 8, position.y + 32)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        super().mousePressEvent(event)
        try:
            self._on_clicked(self._path)
        except (RuntimeError, OSError):
            pass


class FlowEdgeItem(QGraphicsPathItem):
    """Curved arrow between two FlowNodeItems."""

    def __init__(self, edge: FlowEdge, source: FlowNodeItem,
                 target: FlowNodeItem) -> None:
        super().__init__()
        self._edge = edge
        path = QPainterPath()
        sx = source.rect().right()
        sy = source.rect().center().y()
        tx = target.rect().left()
        ty = target.rect().center().y()
        path.moveTo(sx, sy)
        mid_x = (sx + tx) / 2
        path.cubicTo(mid_x, sy, mid_x, ty, tx, ty)
        self.setPath(path)
        self._label: Optional[QGraphicsSimpleTextItem] = None
        if edge.body_key:
            mid = (mid_x, (sy + ty) / 2 - 8)
            label = QGraphicsSimpleTextItem(edge.body_key, self)
            label.setPos(*mid)
            self._label = label
        self.recolour(QGuiApplication.palette())

    def recolour(self, palette: QPalette) -> None:
        """Take the theme's colours."""
        colour = palette.color(_ROLE.PlaceholderText)
        self.setPen(QPen(colour, 1.5))
        if self._label is not None:
            self._label.setBrush(colour)


class FlowGraphScene(QGraphicsScene):
    """Owns one ``FlowNodeItem`` per step plus all the connecting edges."""

    node_selected = Signal(tuple)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._nodes: Dict[Tuple[Any, ...], FlowNodeItem] = {}
        self._recolour()

    def _recolour(self) -> None:
        palette = QGuiApplication.palette()
        self.setBackgroundBrush(palette.color(_ROLE.Window))
        for item in self.items():
            if isinstance(item, (FlowNodeItem, FlowEdgeItem)):
                item.recolour(palette)

    def event(self, event: QEvent) -> bool:
        """Follow a theme switch, which changes the application's palette."""
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            self._recolour()
        return super().event(event)

    def load(self, steps: List[Step]) -> FlowLayout:
        """Replace the scene with a freshly-laid-out ``steps`` tree."""
        self.clear()
        self._nodes.clear()
        layout = layout_steps(steps)
        for position in layout.nodes:
            item = FlowNodeItem(position, self._emit_selected)
            self.addItem(item)
            self._nodes[position.path] = item
        for edge in layout.edges:
            source = self._nodes.get(edge.source)
            target = self._nodes.get(edge.target)
            if source is None or target is None:
                continue
            self.addItem(FlowEdgeItem(edge, source, target))
        if layout.nodes:
            self.setSceneRect(
                -20.0, -20.0,
                layout.width + 40.0, layout.height + 40.0,
            )
        else:
            self.setSceneRect(-20.0, -20.0,
                               NODE_WIDTH + 40.0, NODE_HEIGHT + 40.0)
        return layout

    def _emit_selected(self, path: Tuple[Any, ...]) -> None:
        self.node_selected.emit(path)

    def node_paths(self) -> List[Tuple[Any, ...]]:
        return list(self._nodes.keys())


__all__ = ["FlowEdgeItem", "FlowGraphScene", "FlowNodeItem"]
