"""What a batch on background desktops needs to know: the actions, the data, how many at once and where to keep it."""
import functools
from typing import Any, Dict, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from je_auto_control.gui._i18n_helpers import TranslatableMixin
from je_auto_control.gui.adaptive.surfaces import set_role
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
from je_auto_control.utils.background_desktop.sessions import MAX_SESSIONS

_ACTIONS_FILTER = "JSON (*.json)"
_ROWS_FILTER = "CSV, JSON, Excel (*.csv *.json *.xlsx)"
_RECORD_FILTER = "JSON Lines (*.jsonl)"


class BatchDialog(TranslatableMixin, QDialog):
    """Asks for a batch; ``asked`` carries what ``run_background_batch`` takes, once OK was pressed."""

    asked = Signal(dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tr_init()
        self.setWindowTitle(language_wrapper.translate("bgd_batch_title", "Batch"))
        self.setMinimumWidth(520)
        self._actions, self._rows, self._record = QLineEdit(), QLineEdit(), QLineEdit()
        self._parallel = QSpinBox()
        self._parallel.setRange(1, MAX_SESSIONS)
        self._parallel.setValue(4)
        self._only_failed = self._tr(QCheckBox(), "bgd_batch_only_failed")
        form = QFormLayout()
        form.addRow(self._tr(QLabel(), "bgd_batch_actions"), self._with_browse(self._actions, _ACTIONS_FILTER))
        form.addRow(self._tr(QLabel(), "bgd_batch_rows"), self._with_browse(self._rows, _ROWS_FILTER))
        form.addRow(self._tr(QLabel(), "bgd_batch_parallel"), self._parallel)
        form.addRow(self._tr(QLabel(), "bgd_batch_record"),
                    self._with_browse(self._record, _RECORD_FILTER, save=True))
        form.addRow("", self._only_failed)
        self._hint = self._tr(QLabel(), "bgd_batch_hint")
        self._hint.setWordWrap(True)
        set_role(self._hint, "hint")
        self._buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self._hint)
        layout.addWidget(self._buttons)
        for field in (self._actions, self._rows, self._record):
            field.textChanged.connect(self._check)
        self._only_failed.toggled.connect(self._check)
        self._check()

    def _with_browse(self, field: QLineEdit, file_filter: str, save: bool = False) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(field, stretch=1)
        button = self._tr(QPushButton(), "bgd_batch_browse")
        button.clicked.connect(functools.partial(self._browse, field, file_filter, save))
        row.addWidget(button)
        return box

    def _browse(self, field: QLineEdit, file_filter: str, save: bool, _checked: bool = False) -> None:
        # An existing record is named to go on with it, not to be written over: the batch refuses to do that.
        path = (QFileDialog.getSaveFileName(self, "", field.text(), file_filter,
                                            options=QFileDialog.Option.DontConfirmOverwrite)[0] if save
                else QFileDialog.getOpenFileName(self, "", field.text(), file_filter)[0])
        if path:
            field.setText(path)

    def _check(self) -> None:
        """OK only once there is enough to run: the two files, and the record when going on from one."""
        ready = bool(self._actions.text().strip() and self._rows.text().strip()
                     and (self._record.text().strip() or not self._only_failed.isChecked()))
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ready)

    def accept(self) -> None:
        """Hand over the batch and close."""
        self.asked.emit(self.settings())
        super().accept()

    def settings(self) -> Dict[str, Any]:
        """The arguments of ``run_background_batch``, but for the mode, which the tab's own field says."""
        return {"actions": self._actions.text().strip(), "rows": self._rows.text().strip(),
                "max_parallel": self._parallel.value(), "record_path": self._record.text().strip() or None,
                "only_failed": self._only_failed.isChecked()}
