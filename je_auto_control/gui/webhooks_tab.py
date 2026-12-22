"""Webhooks tab: bind HTTP requests to action scripts.

Starting and stopping the server and adding or removing a webhook first ask
RBAC for ``AC_webhook_start`` / ``_stop`` / ``_add`` / ``_remove``; a refusal
is shown in the tab and the server is not touched.
"""
from typing import Callable, Optional

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QFileDialog, QFormLayout, QGroupBox,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from je_auto_control.gui._authorize import RefusalLabel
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
from je_auto_control.utils.triggers.webhook_server import (
    default_webhook_server,
)


_REFRESH_MS = 1000
_DEFAULT_METHODS = ("POST", "GET", "PUT", "DELETE")


def _t(key: str) -> str:
    return language_wrapper.translate(key, key)


class WebhooksTab(TranslatableMixin, QWidget):
    """GUI front-end for :data:`default_webhook_server`."""

    #: Commands shown as an icon inside the field they fill.
    FIELD_COMMANDS = {"wh_browse": "_script_input"}

    #: Checked against the active RBAC role when the page is shown.
    REQUIRED_COMMANDS = ("AC_webhook_start", "AC_webhook_stop", "AC_webhook_add", "AC_webhook_remove")

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tr_init()
        self._host_input = QLineEdit("127.0.0.1")
        self._port_input = QSpinBox()
        self._port_input.setRange(0, 65535)
        self._port_input.setValue(0)
        self._status_label = QLabel()
        self._refusal = RefusalLabel()
        self._server_op = SlowOp(self)
        self._path_input = QLineEdit()
        self._path_input.setPlaceholderText("/jobs")
        self._script_input = QLineEdit()
        self._token_input = QLineEdit()
        self._token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._method_checks = {
            method: QCheckBox(method) for method in _DEFAULT_METHODS
        }
        self._method_checks["POST"].setChecked(True)
        self._table = QTableWidget(0, 6)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tr_cells(self._table)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive,
        )
        self._table.horizontalHeader().setStretchLastSection(True)
        self._apply_table_headers()
        self._build_layout()
        self._timer = QTimer(self)
        self._timer.setInterval(_REFRESH_MS)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    def dispose(self) -> None:
        """Release what the tab holds beyond its widgets: its refresh timer (the server itself keeps running).

        Called by ``close_tab(key, release=True)`` before the widget is deleted; safe to call twice.
        """
        release_resources(self)

    def retranslate(self) -> None:
        TranslatableMixin.retranslate(self)
        self._apply_table_headers()
        self._apply_status()

    def _apply_table_headers(self) -> None:
        self._table.setHorizontalHeaderLabels([
            _t("wh_col_id"), _t("wh_col_path"), _t("wh_col_methods"),
            _t("wh_col_script"), _t("wh_col_fired"), _t("wh_col_token"),
        ])

    def _build_layout(self) -> None:
        # Start/stop/browse/register/remove commands run from the Actions
        # menu; the tab keeps only the inputs, the table, and the status.
        root = QVBoxLayout(self)
        root.setSpacing(12)

        server_box = self._tr(QGroupBox(), "wh_server_group")
        server_layout = QVBoxLayout(server_box)
        server_layout.addLayout(flow_of(
            field_pair(self._tr(QLabel(), "wh_host_label"), self._host_input),
            field_pair(self._tr(QLabel(), "wh_port_label"), self._port_input),
        ))
        self._status_label.setWordWrap(True)
        set_role(self._status_label, "hint")
        server_layout.addWidget(self._status_label)
        server_layout.addWidget(self._refusal)
        root.addWidget(server_box)

        add_box = self._tr(QGroupBox(), "wh_add_group")
        add_layout = QFormLayout(add_box)
        add_layout.addRow(self._tr(QLabel(), "wh_path_label"), self._path_input)
        add_layout.addRow(self._tr(QLabel(), "wh_script_label"), self._script_input)
        methods = QWidget()
        methods.setProperty("role", "bare")
        methods.setLayout(flow_of(*self._method_checks.values()))
        add_layout.addRow(self._tr(QLabel(), "wh_methods_label"), methods)
        self._tr(self._token_input, "wh_token_placeholder")
        add_layout.addRow(self._tr(QLabel(), "wh_token_label"), self._token_input)
        root.addWidget(add_box)

        root.addWidget(Card().add(self._table, stretch=1), stretch=1)

    def menu_actions(self) -> list[tuple[str, Callable[[], None]]]:
        """Expose tab commands to the window-level Actions menu."""
        return [
            ("wh_start", self._on_start),
            ("wh_stop", self._on_stop),
            ("wh_browse", self._on_browse),
            ("wh_register", self._on_register),
            ("wh_remove", self._on_remove),
        ]

    def _on_start(self) -> None:
        if self._server_op.busy:        # still stopping: the port is not free yet
            return
        if not self._refusal.allows("AC_webhook_start"):
            return
        host = self._host_input.text().strip() or "127.0.0.1"
        port = int(self._port_input.value())
        try:
            bound_host, bound_port = default_webhook_server.start(host, port)
        except OSError as error:
            QMessageBox.warning(self, _t("wh_start"), str(error))
            return
        self._port_input.setValue(bound_port)
        QMessageBox.information(
            self, _t("wh_start"),
            _t("wh_started").replace("{host}", bound_host)
                            .replace("{port}", str(bound_port)),
        )
        self._refresh()

    def _on_stop(self) -> None:
        # stop() shuts the HTTP server down and joins its thread (up to 2 s),
        # which used to hold the GUI thread; a second Stop is ignored.
        if not self._refusal.allows("AC_webhook_stop"):
            return
        if self._server_op.run(default_webhook_server.stop, on_done=self._on_server_stopped,
                               on_error=self._on_server_stopped, retain_failure=True):
            self._refresh()

    def _on_server_stopped(self, _outcome: object = None) -> None:
        self._refresh()

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, _t("wh_browse"), "", "JSON (*.json)",
        )
        if path:
            self._script_input.setText(path)

    def _selected_methods(self) -> list[str]:
        return [m for m, c in self._method_checks.items() if c.isChecked()]

    def _on_register(self) -> None:
        if not self._refusal.allows("AC_webhook_add"):
            return
        path = self._path_input.text().strip()
        script = self._script_input.text().strip()
        if not path or not script:
            QMessageBox.warning(self, _t("wh_register"),
                                _t("wh_path_and_script_required"))
            return
        token = self._token_input.text().strip() or None
        try:
            default_webhook_server.add(
                path=path, script_path=script,
                methods=self._selected_methods(),
                token=token,
            )
        except ValueError as error:
            QMessageBox.warning(self, _t("wh_register"), str(error))
            return
        self._token_input.clear()
        self._refresh()

    def _on_remove(self) -> None:
        row = self._table.currentRow()
        if row < 0:
            return
        item = self._table.item(row, 0)
        if item is None or not self._refusal.allows("AC_webhook_remove"):
            return
        default_webhook_server.remove(item.text())
        self._refresh()

    def _refresh(self) -> None:
        self._apply_status()
        with kept_selection(self._table):
            self._fill_table()

    def _apply_status(self) -> None:
        bound = default_webhook_server.bound_address
        if self._server_op.busy:
            self._status_label.setText(_t("gui_op_stopping"))
        elif default_webhook_server.is_running and bound is not None:
            self._status_label.setText(
                _t("wh_running")
                .replace("{host}", bound[0])
                .replace("{port}", str(bound[1])),
            )
        else:
            self._status_label.setText(_t("wh_stopped"))

    def _fill_table(self) -> None:
        rows = default_webhook_server.list_webhooks()
        self._table.setRowCount(len(rows))
        for row, trigger in enumerate(rows):
            values = (
                trigger.webhook_id,
                trigger.path,
                ",".join(trigger.methods),
                trigger.script_path,
                str(trigger.fired),
            )
            items = [QTableWidgetItem(text) for text in values]
            items.append(keyed_cell("wh_yes" if trigger.token else "wh_no"))
            for col, item in enumerate(items):
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self._table.setItem(row, col, item)
