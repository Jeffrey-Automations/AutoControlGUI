"""Triggers tab: image / window / pixel / file event watchers."""
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple, TypedDict

from PySide6.QtCore import QTimer
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QLabel, QLineEdit,
    QMessageBox, QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from je_auto_control.gui._dispose import release_resources
from je_auto_control.gui._i18n_cells import keyed_cell
from je_auto_control.gui._i18n_helpers import TranslatableMixin
from je_auto_control.gui._qt_typed import kept_selection
from je_auto_control.gui._slow_op import SlowOp
from je_auto_control.gui.adaptive.flow_layout import field_pair, flow_of
from je_auto_control.gui.adaptive.surfaces import Card, set_role
from je_auto_control.gui.language_wrapper.multi_language_wrapper import (
    language_wrapper,
)
from je_auto_control.utils.triggers.trigger_engine import (
    AllOfTrigger, AnyOfTrigger, CronTrigger, FilePathTrigger,
    ImageAppearsTrigger, PixelColorTrigger, SequenceTrigger,
    WindowAppearsTrigger, _TriggerBase, default_trigger_engine,
)


def _t(key: str) -> str:
    return language_wrapper.translate(key, key)


_TYPE_KEYS = (
    "tr_type_image", "tr_type_window", "tr_type_pixel", "tr_type_file",
    "tr_type_cron",
)


#: Which composite trigger each "combine" button builds.
COMPOSITE_BY_MODE: Dict[str, type] = {
    "all": AllOfTrigger, "any": AnyOfTrigger, "sequence": SequenceTrigger,
}


class _TriggerOptions(TypedDict):
    trigger_id: str
    script_path: str
    repeat: bool


def children_to_combine(ids: Sequence[str],
                        triggers: Iterable[Any]) -> List[Any]:
    """The triggers named by ``ids``, or ``[]`` when fewer than two resolve.

    Ids that no longer name a trigger are dropped: the table can outlive a
    removal, and combining one trigger with nothing is not a composite.
    """
    by_id = {trigger.trigger_id: trigger for trigger in triggers}
    children = [by_id[tid] for tid in ids if tid in by_id]
    return children if len(children) >= 2 else []


class TriggersTab(TranslatableMixin, QWidget):
    """Build triggers, run the engine, inspect the table."""

    #: Commands shown as an icon inside the field they fill.
    FIELD_COMMANDS = {"browse": "_script_input"}

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tr_init()
        self._script_input = QLineEdit()
        self._repeat_check = self._tr(QCheckBox(), "tr_repeat")
        self._repeat_check.setChecked(True)
        self._type_combo = QComboBox()
        self._apply_type_combo()
        self._stack = QStackedWidget()
        self._image_widgets = self._build_image_form()
        self._window_widgets = self._build_window_form()
        self._pixel_widgets = self._build_pixel_form()
        self._file_widgets = self._build_file_form()
        self._cron_widgets = self._build_cron_form()
        self._status = QLabel()
        self._engine_op = SlowOp(self)
        self._apply_status()
        self._table = QTableWidget(0, 5)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._tr_cells(self._table)
        self._table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(
            QTableWidget.SelectionMode.ExtendedSelection)
        self._apply_table_headers()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._refresh)
        self._build_layout()
        self._type_combo.currentIndexChanged.connect(self._stack.setCurrentIndex)

    def _apply_type_combo(self) -> None:
        current = self._type_combo.currentIndex()
        self._type_combo.blockSignals(True)
        self._type_combo.clear()
        self._type_combo.addItems([_t(k) for k in _TYPE_KEYS])
        if 0 <= current < self._type_combo.count():
            self._type_combo.setCurrentIndex(current)
        self._type_combo.blockSignals(False)

    def _apply_table_headers(self) -> None:
        self._table.setHorizontalHeaderLabels([
            _t("tr_col_id"), _t("tr_col_type"),
            _t("tr_col_detail"), _t("tr_col_fired"), _t("tr_col_enabled"),
        ])

    def sync_with_engine(self) -> None:
        """Show the engine's own state and poll while it runs.

        The tab kept its own running flag, so an engine started from
        Tools > Start (or a script) still read "stopped" and was not polled.
        """
        running = default_trigger_engine.is_running and not self._engine_op.busy
        if running and not self._timer.isActive():
            self._timer.start()
        elif not running and self._timer.isActive():
            self._timer.stop()
        self._apply_status()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802  # reason: Qt override
        """Catch up with an engine started or stopped elsewhere while hidden."""
        super().showEvent(event)
        self.sync_with_engine()

    def _apply_status(self) -> None:
        if self._engine_op.busy:
            key = "gui_op_stopping"
        else:
            key = "tr_engine_running" if default_trigger_engine.is_running else "tr_engine_stopped"
        self._status.setText(_t(key))

    def dispose(self) -> None:
        """Release what the tab holds beyond its widgets: its poll timer (the engine itself keeps running).

        Called by ``close_tab(key, release=True)`` before the widget is deleted; safe to call twice.
        """
        release_resources(self)

    def retranslate(self) -> None:
        TranslatableMixin.retranslate(self)
        self._apply_type_combo()
        self._apply_table_headers()
        self._apply_status()

    def _build_layout(self) -> None:
        # Browse/add/remove/combine/start/stop commands run from the Actions
        # menu; the tab keeps only the inputs, the table, and the status.
        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._stack.setProperty("role", "bare")
        options = flow_of(self._repeat_check,
                          field_pair(self._tr(QLabel(), "tr_type_label"), self._type_combo))
        inputs = Card().add(self._field_row("tr_script_label", self._script_input))
        root.addWidget(inputs.add(options).add(self._stack))
        root.addWidget(Card().add(self._table, stretch=1), stretch=1)
        self._status.setWordWrap(True)
        set_role(self._status, "hint")
        root.addWidget(self._status)

    def _field_row(self, label_key: str, field: QWidget,
                   button: Optional[QWidget] = None) -> QWidget:
        """A label, a field taking the rest of the line, and an optional button after it."""
        row = field_pair(self._tr(QLabel(), label_key), field)
        layout = row.layout()
        if button is not None and layout is not None:
            layout.addWidget(button)
        return row

    def _add_page(self, *rows: QWidget) -> None:
        """Stack one trigger type's inputs, one row under another, as a page of the type stack."""
        page = QWidget()
        page.setProperty("role", "bare")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        for row in rows:
            layout.addWidget(row)
        self._stack.addWidget(page)

    def menu_actions(self) -> List[Tuple[str, Callable[[], None]]]:
        """Expose tab commands to the window-level Actions menu."""
        return [
            ("browse", self._browse_script),
            ("tr_add", self._on_add),
            ("tr_remove_selected", self._on_remove),
            ("tr_combine_all", lambda: self._on_combine("all")),
            ("tr_combine_any", lambda: self._on_combine("any")),
            ("tr_combine_seq", lambda: self._on_combine("sequence")),
            ("tr_start_engine", self._on_start),
            ("tr_stop_engine", self._on_stop),
        ]

    def _build_image_form(self) -> Dict[str, QLineEdit]:
        path_input = QLineEdit()
        threshold_input = QLineEdit("0.8")
        browse = self._tr(QPushButton(), "browse")
        browse.setProperty("line_edit", path_input)
        browse.clicked.connect(self._on_browse_image)     # a method: a lambda over self kept the tab alive
        threshold = QWidget()
        threshold.setProperty("role", "bare")
        threshold.setLayout(flow_of(field_pair(self._tr(QLabel(), "tr_threshold_label"), threshold_input)))
        self._add_page(self._field_row("tr_image_label", path_input, browse), threshold)
        return {"path": path_input, "threshold": threshold_input}

    def _build_window_form(self) -> Dict[str, QLineEdit]:
        title_input = QLineEdit()
        self._add_page(self._field_row("tr_title_contains_label", title_input))
        return {"title": title_input}

    def _build_pixel_form(self) -> Dict[str, QLineEdit]:
        x_input = QLineEdit("0")
        y_input = QLineEdit("0")
        r_input = QLineEdit("0")
        g_input = QLineEdit("0")
        b_input = QLineEdit("0")
        tol_input = QLineEdit("8")
        channels = QWidget()
        channels.setProperty("role", "bare")
        channels.setLayout(flow_of(*(field_pair(QLabel(label), field) for label, field in (
            ("X:", x_input), ("Y:", y_input), ("R:", r_input), ("G:", g_input),
            ("B:", b_input), ("\u00b1:", tol_input)))))
        self._add_page(channels)
        return {"x": x_input, "y": y_input, "r": r_input,
                "g": g_input, "b": b_input, "tol": tol_input}

    def _build_file_form(self) -> Dict[str, QLineEdit]:
        path_input = QLineEdit()
        browse = self._tr(QPushButton(), "browse")
        browse.setProperty("line_edit", path_input)
        browse.clicked.connect(self._on_browse_watch)
        self._add_page(self._field_row("tr_watch_label", path_input, browse))
        return {"path": path_input}

    def _browse_target(self) -> Optional[QLineEdit]:
        button = self.sender()
        line = button.property("line_edit") if button is not None else None
        return line if isinstance(line, QLineEdit) else None

    def _on_browse_image(self) -> None:
        line = self._browse_target()
        if line is not None:
            self._browse_image(line)

    def _on_browse_watch(self) -> None:
        line = self._browse_target()
        if line is not None:
            self._browse_watch(line)

    def _browse_script(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, _t("tr_dialog_select_script"), "", "JSON (*.json)",
        )
        if path:
            self._script_input.setText(path)

    def _browse_image(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, _t("tr_dialog_select_image"), "", "Images (*.png *.jpg *.bmp)",
        )
        if path:
            target.setText(path)

    def _browse_watch(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, _t("tr_dialog_select_file"), "")
        if path:
            target.setText(path)

    def _on_add(self) -> None:
        script = self._script_input.text().strip()
        if not script:
            QMessageBox.warning(self, _t("gui_error_title"), _t("tr_script_required"))
            return
        try:
            trigger = self._build_trigger(script)
        except ValueError as error:
            QMessageBox.warning(self, _t("gui_error_title"), str(error))
            return
        default_trigger_engine.add(trigger)
        self._refresh()

    def _build_trigger(self, script: str) -> _TriggerBase:
        idx = self._type_combo.currentIndex()
        common: _TriggerOptions = {"trigger_id": "", "script_path": script,
                                   "repeat": self._repeat_check.isChecked()}
        if idx == 0:
            return ImageAppearsTrigger(
                image_path=self._image_widgets["path"].text().strip(),
                threshold=float(self._image_widgets["threshold"].text() or "0.8"),
                **common,
            )
        if idx == 1:
            return WindowAppearsTrigger(
                title_substring=self._window_widgets["title"].text().strip(),
                **common,
            )
        if idx == 2:
            return self._build_pixel_trigger(common)
        if idx == 3:
            return FilePathTrigger(
                watch_path=self._file_widgets["path"].text().strip(),
                **common,
            )
        return CronTrigger(
            cron=self._cron_widgets["cron"].text().strip() or "* * * * *",
            **common,
        )

    def _build_cron_form(self) -> Dict[str, QLineEdit]:
        cron_input = QLineEdit("* * * * *")
        self._add_page(self._field_row("tr_cron_label", cron_input))
        return {"cron": cron_input}

    def _build_pixel_trigger(self, common: _TriggerOptions) -> PixelColorTrigger:
        w = self._pixel_widgets
        return PixelColorTrigger(
            x=int(w["x"].text() or "0"), y=int(w["y"].text() or "0"),
            target_rgb=(int(w["r"].text() or "0"),
                        int(w["g"].text() or "0"),
                        int(w["b"].text() or "0")),
            tolerance=int(w["tol"].text() or "8"),
            **common,
        )

    def _on_remove(self) -> None:
        row = self._table.currentRow()
        if row < 0:
            return
        item = self._table.item(row, 0)
        if item is None:
            return
        default_trigger_engine.remove(item.text())
        self._refresh()

    def _selected_ids(self) -> List[str]:
        """Trigger ids of the selected rows, in row order, without duplicates."""
        rows = sorted({idx.row() for idx in self._table.selectedIndexes()})
        return [item.text() for row in rows
                if (item := self._table.item(row, 0)) is not None]

    def _on_combine(self, mode: str) -> None:
        ids = self._selected_ids()
        if len(ids) < 2:
            QMessageBox.warning(self, _t("gui_error_title"), _t("tr_combine_need_two"))
            return
        script = self._script_input.text().strip()
        if not script:
            QMessageBox.warning(self, _t("gui_error_title"), _t("tr_script_required"))
            return
        children = children_to_combine(
            ids, default_trigger_engine.list_triggers())
        if not children:
            return
        for tid in ids:
            default_trigger_engine.remove(tid)
        default_trigger_engine.add(COMPOSITE_BY_MODE[mode](
            trigger_id="", script_path=script,
            repeat=self._repeat_check.isChecked(), children=children,
        ))
        self._refresh()

    def _on_start(self) -> None:
        if self._engine_op.busy:        # still stopping: starting now would race the join
            return
        default_trigger_engine.start()
        self.sync_with_engine()

    def _on_stop(self) -> None:
        # stop() joins the engine thread, which used to hold the GUI thread
        # for up to 2 s; a second Stop while it is out is ignored.
        if self._engine_op.run(default_trigger_engine.stop, on_done=self._on_engine_stopped,
                               on_error=self._on_engine_stopped, retain_failure=True):
            self.sync_with_engine()

    def _on_engine_stopped(self, _outcome: object = None) -> None:
        self.sync_with_engine()
        self._refresh()

    def _refresh(self) -> None:
        with kept_selection(self._table):       # a trigger can go away between two refreshes
            self._fill_table(default_trigger_engine.list_triggers())

    def _fill_table(self, triggers: Sequence[_TriggerBase]) -> None:
        self._table.setRowCount(len(triggers))
        for row, trigger in enumerate(triggers):
            detail = _describe(trigger)
            for col, value in enumerate((
                trigger.trigger_id, type(trigger).__name__, detail, str(trigger.fired),
            )):
                self._table.setItem(row, col, QTableWidgetItem(value))
            self._table.setItem(row, 4, keyed_cell("tr_yes" if trigger.enabled else "tr_no"))


def _describe(trigger: _TriggerBase) -> str:
    if isinstance(trigger, ImageAppearsTrigger):
        return f"img={trigger.image_path} th={trigger.threshold}"
    if isinstance(trigger, WindowAppearsTrigger):
        return f"title~{trigger.title_substring!r}"
    if isinstance(trigger, PixelColorTrigger):
        return f"({trigger.x},{trigger.y})={trigger.target_rgb} \u00b1{trigger.tolerance}"
    if isinstance(trigger, FilePathTrigger):
        return f"watch={trigger.watch_path}"
    return "?"
