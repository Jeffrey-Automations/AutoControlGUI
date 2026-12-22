"""What is running, on every page at once, and the one button that stops it.

A script started on one page keeps driving the mouse after another page is
opened, and nothing on screen said so: the only way to stop it was a shortcut
no window mentioned. :class:`RunMonitor` watches the execution details every
page publishes together with the process's stoppable runs, and
:class:`RunStatus` shows the answer as a light, a few words and a Stop button
at the end of the tab bar.
"""
from dataclasses import dataclass
from typing import TYPE_CHECKING, List, Optional, Tuple

from PySide6.QtCore import QObject, QPointF, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from je_auto_control.gui._tab_task import TabTask, stop_all_script_runs
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
from je_auto_control.gui.workspace_details import ExecutionDetailsSource, details_sources
from je_auto_control.utils.executor.run_control import active_executions, stop_execution

if TYPE_CHECKING:
    from je_auto_control.gui.workspace import WorkspaceShell

#: How often runs no page started (a hotkey, a trigger, the scheduler) are looked for.
POLL_MS = 500
_ACTIVE_PHASES = ("running", "stopping")
_LABEL_WIDTH = 190


def _t(key: str, default: str) -> str:
    return language_wrapper.translate(key, default)


@dataclass(frozen=True)
class RunState:
    """What runs now: page titles, or none of them when the run was started elsewhere."""

    pages: Tuple[str, ...] = ()
    elsewhere: bool = False
    stopping: bool = False

    @property
    def running(self) -> bool:
        """Whether anything runs at all."""
        return bool(self.pages) or self.elsewhere


def page_source(page: QWidget) -> Optional[ExecutionDetailsSource]:
    """The execution details ``page`` publishes, or ``None`` before its first run."""
    found = page.findChild(ExecutionDetailsSource, options=Qt.FindChildOption.FindDirectChildrenOnly)
    return found if isinstance(found, ExecutionDetailsSource) else None


def stop_page(page: QWidget) -> int:
    """Stop what ``page`` is doing; return how many pieces of work were asked to stop.

    A page that runs something no tab task holds (the recorder, the click
    timer) says how to stop it with a ``stop_running()`` method.
    """
    own = getattr(page, "stop_running", None)
    if callable(own):
        return int(bool(own()))
    return sum(1 for task in page.findChildren(TabTask)
               if task.reported and task.running and not task.stopping and task.stop())


class RunMonitor(QObject):
    """Follows every open page's runs, and the runs no page started."""

    changed = Signal(object)

    def __init__(self, shell: "WorkspaceShell") -> None:
        super().__init__(shell)
        self._shell = shell
        self._state = RunState()
        details_sources().appeared.connect(self._watch)
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.refresh)

    @property
    def state(self) -> RunState:
        """The state last announced."""
        return self._state

    def set_polling(self, enabled: bool) -> None:
        """Look for runs started elsewhere, which announce nothing, only while the window is on screen."""
        if enabled:
            self._timer.start()
            self.refresh()
        else:
            self._timer.stop()

    @Slot(object)
    def _watch(self, source: ExecutionDetailsSource) -> None:
        source.changed.connect(self._on_page_changed)

    @Slot(object)
    def _on_page_changed(self, _snapshot: object) -> None:
        self.refresh()

    def _read(self) -> RunState:
        pages: List[str] = []
        stopping = True
        for title, page in self._shell.open_pages():
            source = page_source(page)
            if source is not None and source.snapshot.phase in _ACTIVE_PHASES:
                pages.append(title)
                stopping = stopping and source.snapshot.phase == "stopping"
        if pages:
            return RunState(tuple(pages), False, stopping)
        others = active_executions()
        return RunState((), bool(others), bool(others) and all(run["stopping"] for run in others))

    @Slot()
    def refresh(self) -> None:
        """Look again, and announce a state that changed."""
        state = self._read()
        if state != self._state:
            self._state = state
            self.changed.emit(state)

    def stop_all(self) -> int:
        """Stop every open page's work and every stoppable run; return how many were asked.

        Asked again while everything is already stopping, it also interrupts
        the cleanup the runs are in.
        """
        asked = sum(stop_page(page) for _title, page in self._shell.open_pages())
        for run in active_executions():
            if not run["stopping"]:         # a page may have asked its own just now; twice would cut its cleanup short
                asked += stop_execution(str(run["run_id"]), reason="stopped from the GUI")
        if not asked:
            asked = stop_all_script_runs()
        self.refresh()
        return asked


class _Light(QWidget):
    """A small lamp: hollow while nothing runs, filled in the stop colour while something does."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("RunLight")
        self.setFixedSize(12, 20)
        self._lit = False

    @property
    def lit(self) -> bool:
        """Whether the lamp is on."""
        return self._lit

    def set_lit(self, lit: bool) -> None:
        """Switch the lamp."""
        self._lit = lit
        self.setProperty("lit", lit)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802  # reason: Qt override
        """The lamp's fixed size."""
        return QSize(12, 20)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802  # reason: Qt override
        """Draw it in the colour the style sheet gives this widget's text."""
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            colour = self.palette().color(self.foregroundRole())
            painter.setPen(colour)
            painter.setBrush(colour if self._lit else Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(self.width() / 2, self.height() / 2), 4.0, 4.0)
        finally:
            painter.end()


class RunStatus(QWidget):
    """The light, what runs, and Stop."""

    def __init__(self, monitor: RunMonitor, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("RunStatus")
        self._monitor = monitor
        self.light = _Light(self)
        self.label = QLabel(self)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setProperty("role", "hint")
        # A fixed width: the tab bar beside it must not jump each time a run starts or ends.
        self.label.setFixedWidth(_LABEL_WIDTH)
        self.label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.stop = QPushButton(self)
        self.stop.setObjectName("StopButton")
        self.stop.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.stop.setAutoDefault(False)
        self.stop.clicked.connect(monitor.stop_all)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 4, 2)
        layout.setSpacing(8)
        layout.addWidget(self.label)
        layout.addWidget(self.light)
        layout.addWidget(self.stop)
        monitor.changed.connect(self.show_state)
        self.show_state(monitor.state)

    def set_compact(self, compact: bool) -> None:
        """Leave out the words where the window is too narrow for them; the light and Stop stay."""
        self.label.setHidden(compact)

    def _words(self, state: RunState) -> str:
        if not state.running:
            return _t("run_status_ready", "Nothing running")
        if state.stopping:
            return _t("run_status_stopping", "Stopping…")
        if len(state.pages) > 1:
            return _t("run_status_many", "{count} pages running").format(count=len(state.pages))
        if state.pages:
            return _t("run_status_page", "Running: {page}").format(page=state.pages[0])
        return _t("run_status_elsewhere", "A script is running")

    @Slot(object)
    def show_state(self, state: RunState) -> None:
        """Show ``state``; Stop can be pressed only while there is something to stop."""
        words = self._words(state)
        self.label.setText(self.label.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, _LABEL_WIDTH))
        self.light.set_lit(state.running)
        self.light.setToolTip(words)
        self.light.setAccessibleName(words)
        self.label.setToolTip(words)
        self.stop.setText(_t("run_status_stop", "Stop"))
        self.stop.setToolTip(_t("run_status_stop_hint", "Stop everything that is running (Ctrl+4)"))
        self.stop.setEnabled(state.running)

    def retranslate(self) -> None:
        """Say the current state again in the active language."""
        self.show_state(self._monitor.state)


__all__ = ["RunMonitor", "RunState", "RunStatus", "page_source", "stop_page"]
