"""Move the execution details beside the tabs or into a drawer as the window's width class changes.

Expanded windows dock the details as a column beside the tabs; medium and
compact ones open them as a drawer over the tabs, so the tabs keep the width.
The features themselves live on the workspace's home page, which needs no
rearranging: its category cards reflow into fewer columns on their own.
"""
from typing import Optional

from PySide6.QtCore import QEvent, QObject, Signal
from PySide6.QtWidgets import QMainWindow

from je_auto_control.gui.adaptive.breakpoints import WidthClass, classify
from je_auto_control.gui.workspace import WorkspaceShell


class AdaptiveWindowLayout(QObject):
    """Decides where the execution details go for the window's width."""

    #: Emitted with the new :class:`WidthClass` value whenever the window crosses a breakpoint.
    width_class_changed = Signal(str)

    def __init__(self, window: QMainWindow, workspace: WorkspaceShell) -> None:
        super().__init__(window)
        self._window, self._workspace = window, workspace
        self.width_class: Optional[WidthClass] = None
        window.installEventFilter(self)
        self.update(window.width())

    @property
    def compact(self) -> bool:
        """Whether the window is in its narrowest arrangement."""
        return self.width_class is WidthClass.COMPACT

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802  # reason: Qt override
        """Re-classify the window on every resize."""
        if watched is self._window and event.type() == QEvent.Type.Resize:
            self.update(self._window.width())
        return False

    def update(self, width: int) -> None:
        """Rearrange the details if ``width`` puts the window in a different class."""
        new = classify(max(0, width), self.width_class)
        if new is self.width_class:
            return
        self.width_class = new
        self._workspace.set_details_overlay(new is not WidthClass.EXPANDED)
        self.width_class_changed.emit(new.value)
