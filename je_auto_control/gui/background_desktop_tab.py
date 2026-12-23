"""Background Desktop tab: run an application on a hidden desktop, see it and drive it without the user's screen.

A thin view over :mod:`je_auto_control.utils.background_desktop.sessions`:
the overview shows every open session with a small picture and its state; the
commands act on the one chosen there. For that one the tab lists the windows
and shows the selected window's picture (a click on the picture clicks the
window there) and its controls. A batch over a data file runs beside all this.
Every call runs off the GUI thread through :class:`SlowOp`; the commands are
in the Actions menu.
"""
import base64
import functools
import json
import shlex
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from je_auto_control.gui._background_batch_dialog import BatchDialog
from je_auto_control.gui._background_sessions import SessionsOverview
from je_auto_control.gui._i18n_helpers import TranslatableMixin
from je_auto_control.gui._qt_typed import decoded_image
from je_auto_control.gui._slow_op import SlowOp, app_stop_queue
from je_auto_control.gui.adaptive.surfaces import Card, set_role
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
from je_auto_control.utils.background_desktop import sessions
from je_auto_control.utils.background_desktop.batch import run_background_batch
from je_auto_control.utils.background_desktop.desktop import background_desktop_support
from je_auto_control.utils.background_regression import run_background_regression
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.executor.run_control import ExecutionStopped, StopToken, stoppable_run
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

_COLUMNS = ("window", "title", "pid", "size")
_MODES = ("hidden", "offscreen")
#: The widest the window's picture is shown; a click is scaled back by the same factor.
_PREVIEW_WIDTH = 640
_JSON_FILE_FILTER = "JSON (*.json)"


def _t(key: str) -> str:
    return language_wrapper.translate(key, key)


def split_command_line(text: str) -> List[str]:
    """A typed command line as an argv list (Windows quoting: backslashes stay, quotes group)."""
    return [part[1:-1] if len(part) >= 2 and part[0] == part[-1] == '"' else part
            for part in shlex.split(text, posix=False)]


def launched_windows(session: str, argv: List[str], directory: Optional[str], chromium: bool,
                     electron: bool, unmodified: bool) -> List[Dict[str, Any]]:
    """Launch a program, give its first window time to show, and list what shows."""
    sessions.background_launch(session, argv, directory, chromium, electron, unmodified)
    try:
        sessions.background_wait(session)
    except sessions.BackgroundDesktopTimeout as error:      # a program without a window: the list says so
        autocontrol_logger.info("no window yet: %s", error)
    return sessions.background_windows(session)


def run_batch(settings: Dict[str, Any], mode: str, token: StopToken, progress: List[int]) -> Dict[str, Any]:
    """Run a batch until it is done or ``token`` stops it; ``progress`` holds the rows done and how many run."""
    def note(done: int, of: int) -> None:
        progress[:] = done, of

    with stoppable_run(token=token):
        return run_background_batch(mode=mode, on_row=note, **settings).to_dict()


def close_sessions(names: List[str]) -> None:
    """Close the desktops a tab opened that are still open, each whatever happens to another."""
    for name in names:
        try:
            sessions.close_background_desktop(name)
        except (AutoControlException, OSError) as error:
            autocontrol_logger.warning("background desktop %s was not closed: %r", name, error)


class _Picture(QLabel):
    """The window's picture; a left click reports where, in the picture's own pixels."""

    clicked_at = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self.scale = 1.0
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setMinimumHeight(200)

    def show_image(self, image: QImage) -> None:
        """Show a picture, scaled down to fit the preview's width."""
        self.scale = min(1.0, _PREVIEW_WIDTH / max(1, image.width()))
        pixmap = QPixmap.fromImage(image)
        if self.scale < 1.0:
            pixmap = pixmap.scaledToWidth(_PREVIEW_WIDTH, Qt.TransformationMode.SmoothTransformation)
        self.setPixmap(pixmap)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802  # reason: Qt override
        """Report a left click on the picture in the window's own coordinates."""
        if event.button() == Qt.MouseButton.LeftButton and not self.pixmap().isNull():
            point = event.position()
            self.clicked_at.emit(int(point.x() / self.scale), int(point.y() / self.scale))
        super().mousePressEvent(event)


class BackgroundDesktopTab(TranslatableMixin, QWidget):
    """Open hidden desktops, launch programs there, and see and drive the windows of the chosen one."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tr_init()
        self._session: Optional[str] = None
        self._opened_here: Set[str] = set()
        self._op, self._batch_op = SlowOp(self), SlowOp(self)
        #: The session a running call is about, or ``None`` for one about no session, and what takes its answer.
        self._asked: Tuple[Optional[str], Callable[[Any], None]] = (None, self._after_input)
        self._batch_stop, self._batch_progress = StopToken(), [0, 0]
        self._overview = SessionsOverview()
        self._command, self._directory = QLineEdit(), QLineEdit()
        self._text, self._key = QLineEdit(), QLineEdit("enter")
        self._fields = QLineEdit()
        self._table = QTableWidget(0, len(_COLUMNS))
        self._picture = _Picture()
        self._controls = QListWidget()
        self._mode, self._chromium, self._wake = QComboBox(), QCheckBox(), QCheckBox()
        self._electron, self._unmodified, self._probe = QCheckBox(), QCheckBox(), QLineEdit()
        for mode in _MODES:
            self._mode.addItem(mode, mode)
        self._status, self._batch_label = QLabel(), QLabel()
        self._status_text, self._batch_text = self._keyed(self._status), self._keyed(self._batch_label)
        self._build_layout()
        self._overview.chosen.connect(self._choose)
        self._overview.gone.connect(self._session_gone)
        self._overview.turned.connect(self._show_progress)
        self._picture.clicked_at.connect(self._click_at)
        support = background_desktop_support()
        if support["available"]:
            self._status_text.show("bgd_status_closed")
        else:
            self._status_text.show("bgd_unsupported")

    def _build_layout(self) -> None:
        root = QVBoxLayout(self)
        root.addWidget(Card("bgd_sessions_title").add(self._overview))
        self._batch_label.setWordWrap(True)
        self._batch_label.hide()
        root.addWidget(self._batch_label)
        form = QFormLayout()
        form.addRow(self._tr(QLabel(), "bgd_mode_label"), self._mode)
        form.addRow("", self._tr(self._wake, "bgd_wake_label"))
        form.addRow(self._tr(QLabel(), "bgd_command_label"), self._command)
        form.addRow("", self._tr(self._chromium, "bgd_chromium_label"))
        form.addRow("", self._tr(self._electron, "bgd_electron_label"))
        form.addRow("", self._tr(self._unmodified, "bgd_unmodified_label"))
        form.addRow(self._tr(QLabel(), "bgd_directory_label"), self._directory)
        form.addRow(self._tr(QLabel(), "bgd_text_label"), self._text)
        form.addRow(self._tr(QLabel(), "bgd_key_label"), self._key)
        form.addRow(self._tr(QLabel(), "bgd_fields_label"), self._fields)
        form.addRow(self._tr(QLabel(), "bgd_probe_label"), self._probe)
        root.addLayout(form)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setMaximumHeight(160)
        root.addWidget(Card().add(self._table))
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self._picture)
        split.addWidget(self._controls)
        root.addWidget(split, stretch=1)
        hint = self._tr(QLabel(), "bgd_click_hint")
        hint.setWordWrap(True)
        set_role(hint, "hint")
        root.addWidget(hint)
        self._status.setWordWrap(True)
        set_role(self._status, "hint")
        root.addWidget(self._status)
        self._apply_translations()

    def _apply_translations(self) -> None:
        self._table.setHorizontalHeaderLabels([_t(f"bgd_col_{column}") for column in _COLUMNS])
        self._probe.setPlaceholderText(_t("bgd_probe_placeholder"))
        self._fields.setPlaceholderText(_t("bgd_fields_placeholder"))
        for index, mode in enumerate(_MODES):
            self._mode.setItemText(index, _t(f"bgd_mode_{mode}"))

    def retranslate(self) -> None:
        """Show every text again in the chosen language."""
        TranslatableMixin.retranslate(self)
        self._overview.retranslate()
        self._apply_translations()

    def menu_actions(self) -> list[tuple[str, Callable[[], None]]]:
        """The tab's commands, for the window's Actions menu."""
        return [
            ("bgd_open_btn", self._open), ("bgd_launch_btn", self._launch), ("bgd_refresh_btn", self._refresh),
            ("bgd_capture_btn", self._capture), ("bgd_controls_btn", self._read_controls),
            ("bgd_state_btn", self._read_state), ("bgd_control_btn", self._write_control),
            ("bgd_type_btn", self._type), ("bgd_key_btn", self._press_key),
            ("bgd_paste_btn", self._paste), ("bgd_copy_btn", self._copy),
            ("bgd_set_text_btn", self._set_text_selected), ("bgd_invoke_btn", self._invoke_selected),
            ("bgd_batch_btn", self._batch), ("bgd_batch_stop_btn", self._stop_batch),
            ("bgd_regression_btn", self._regression), ("bgd_close_btn", self._close),
        ]

    def dispose(self) -> None:
        """Stop the tab's batch and close the desktops opened here, killing what they launched; safe to call twice.

        Closing waits for programs that do not answer, so it goes on off the GUI thread after the tab is gone.
        """
        self._overview.stop()
        self._batch_stop.stop("the tab was closed")
        opened, self._session = sorted(self._opened_here), None
        self._opened_here.clear()
        if opened:
            app_stop_queue().retire(functools.partial(close_sessions, opened))

    # --- running a call off the GUI thread ---------------------------

    def _run(self, work: Callable[[], Any], on_done: Callable[[Any], None], about_session: bool = True) -> bool:
        if self._op.busy:
            self._status_text.show("bgd_status_busy")
            return False
        self._asked = (self._session if about_session else None, on_done)
        return self._op.run(work, on_done=self._answered, on_error=self._failed)

    def _answered(self, result: Any) -> None:
        """Show an answer, unless another session was chosen meanwhile: then show that one's windows instead."""
        session, on_done = self._asked
        if session is None or session == self._session:
            on_done(result)
        elif self._session is not None:
            self._refresh()

    def _failed(self, error: object) -> None:
        self._status_text.show_joined("bgd_status_error", error)

    def _needs_session(self) -> Optional[str]:
        if self._session is None:
            self._status_text.show("bgd_status_closed")
        return self._session

    def _selected_window(self) -> Optional[int]:
        row = self._table.currentRow()
        item = self._table.item(row, 0) if row >= 0 else None
        return int(item.text()) if item is not None else None

    # --- commands ----------------------------------------------------

    def _open(self) -> None:
        self._run(functools.partial(sessions.open_background_desktop, None, self._mode.currentData(),
                                    self._wake.isChecked()), self._opened, about_session=False)

    def _opened(self, result: Dict[str, Any]) -> None:
        self._opened_here.add(result["session"])
        self._show_session(result["session"])
        self._show_windows([])
        self._overview.select(result["session"])

    def _choose(self, name: str) -> None:
        """Another session was chosen in the overview: the commands act on it from now on."""
        if name != self._session:
            self._show_session(name)
            if not self._op.busy:                       # else its answer finds the new session and asks for it
                self._refresh()

    def _session_gone(self, name: str) -> None:
        self._opened_here.discard(name)
        if name == self._session:
            self._show_session(None)
            self._status_text.show("bgd_status_closed")

    def _show_session(self, name: Optional[str]) -> None:
        """Make ``name`` the session the commands act on; what was shown of another is cleared."""
        self._session = name
        self._table.setRowCount(0)
        self._picture.clear()
        self._controls.clear()

    def _launch(self) -> None:
        session, text = self._needs_session(), self._command.text().strip()
        if session is None or not text:
            return
        try:
            argv = split_command_line(text)
        except ValueError as error:
            self._failed(error)
            return
        directory = self._directory.text().strip() or None
        self._run(functools.partial(launched_windows, session, argv, directory, self._chromium.isChecked(),
                                    self._electron.isChecked(), self._unmodified.isChecked()), self._show_windows)

    def _refresh(self) -> None:
        session = self._needs_session()
        if session is not None:
            self._run(functools.partial(sessions.background_windows, session), self._show_windows)

    def _show_windows(self, windows: List[Dict[str, Any]]) -> None:
        self._table.setRowCount(len(windows))
        for row, entry in enumerate(windows):
            values = (entry["window"], entry["title"], entry["pid"], f"{entry['rect'][2]}x{entry['rect'][3]}")
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                self._table.setItem(row, column, item)
        if windows and self._table.currentRow() < 0:
            self._table.selectRow(0)
        self._status_text.show("bgd_status_open", name=self._session or "", count=len(windows))

    def _capture(self) -> None:
        session = self._needs_session()
        if session is not None:
            self._run(functools.partial(sessions.background_capture, session, self._selected_window(),
                                        include_image=True), self._show_capture)

    def _show_capture(self, capture: Dict[str, Any]) -> None:
        self._picture.show_image(decoded_image(base64.b64decode(capture["png_base64"]), "PNG"))
        if capture["blank"]:
            self._status_text.show("bgd_status_blank")
            self._read_controls()

    def _read_controls(self) -> None:
        session = self._needs_session()
        if session is not None:
            self._run(functools.partial(sessions.background_controls, session, self._selected_window()),
                      self._show_controls)

    def _show_controls(self, controls: List[Dict[str, Any]]) -> None:
        self._controls.clear()
        for entry in controls:
            value = "" if entry["value"] is None else " = " + repr(entry["value"])
            text = f"{'  ' * entry['depth']}{entry['role']} {entry['name']!r}{value} @ {entry['center']}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, entry["center"])
            self._controls.addItem(item)

    def _read_state(self) -> None:
        session = self._needs_session()
        if session is not None:
            self._run(functools.partial(sessions.background_state, session, probe=self._probe.text().strip() or None),
                      self._show_state)

    def _show_state(self, state: Dict[str, Any]) -> None:
        self._controls.clear()
        for name, value in state["fields"].items():
            self._controls.addItem(QListWidgetItem(f"{name} = {value!r}"))
        read = "bgd_status_state" if state["revision"] is not None else "bgd_status_probed"
        self._status_text.show(read, schema=state["schema"], version=state["version"], revision=state["revision"])

    def _write_control(self) -> None:
        session, raw = self._needs_session(), self._fields.text().strip()
        if session is None or not raw:
            return
        try:
            fields = json.loads(raw)
        except ValueError as error:
            self._status_text.show("bgd_control_bad_json", error=str(error))
            return
        self._run(functools.partial(sessions.background_control, session, fields), self._wrote_control)

    def _wrote_control(self, result: Dict[str, Any]) -> None:
        self._status_text.show("bgd_status_control", schema=result["schema"], version=result["version"],
                               revision=result["revision"], count=len(result["fields"]))

    def _selected_control(self) -> Optional[List[int]]:
        item = self._controls.currentItem()
        center = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if center is None:
            self._status_text.show("bgd_no_control")
        return center

    def _set_text_selected(self) -> None:
        session, center = self._needs_session(), self._selected_control()
        if session is not None and center is not None:
            x, y = center
            self._run(functools.partial(sessions.background_set_text, session, self._selected_window(), x, y,
                                        self._text.text()), self._after_input)

    def _invoke_selected(self) -> None:
        session, center = self._needs_session(), self._selected_control()
        if session is not None and center is not None:
            x, y = center
            self._run(functools.partial(sessions.background_invoke, session, self._selected_window(), x, y),
                      self._after_input)

    def _click_at(self, x: int, y: int) -> None:
        session = self._needs_session()
        if session is not None:
            self._run(functools.partial(sessions.background_click, session, self._selected_window(), x, y),
                      self._after_input)

    def _type(self) -> None:
        session, text = self._needs_session(), self._text.text()
        if session is not None and text:
            self._run(functools.partial(sessions.background_type, session, self._selected_window(), text),
                      self._after_input)

    def _press_key(self) -> None:
        session, key = self._needs_session(), self._key.text().strip()
        if session is not None and key:
            self._run(functools.partial(sessions.background_press_key, session, self._selected_window(), key),
                      self._after_input)

    def _paste(self) -> None:
        session, text = self._needs_session(), self._text.text()
        if session is not None and text:
            self._run(functools.partial(sessions.background_paste, session, self._selected_window(), text),
                      self._after_input)

    def _copy(self) -> None:
        session = self._needs_session()
        if session is not None:
            self._run(functools.partial(sessions.background_copy, session, self._selected_window()), self._copied)

    def _copied(self, result: Dict[str, Any]) -> None:
        """Show what the program copied where it can be used again: the tab's text field."""
        self._text.setText(result["text"])
        self._status_text.show("bgd_status_copied", count=len(result["text"]))

    def _after_input(self, _result: object) -> None:
        self._capture()

    def _close(self) -> None:
        session = self._needs_session()
        if session is not None and self._run(functools.partial(sessions.close_background_desktop, session),
                                             self._closed, about_session=False):
            self._session = None

    def _pick_spec(self) -> str:
        path, _ = QFileDialog.getOpenFileName(self, _t("bgd_regression_pick"), "", _JSON_FILE_FILTER)
        return path

    def _regression(self) -> None:
        """Run a regression spec on a desktop of its own; the tab's desktop, if open, is left as it is."""
        path = self._pick_spec()
        if path:
            self._run(functools.partial(run_background_regression, path), self._regression_done, about_session=False)

    def _regression_done(self, report: Dict[str, Any]) -> None:
        final = Path(report["folder"]) / "final.png"
        if final.is_file():
            self._picture.show_image(decoded_image(final.read_bytes(), "PNG"))
        checks = report.get("checks") or []
        self._status_text.show("bgd_status_regression_passed" if report["passed"] else "bgd_status_regression_failed",
                               name=report["name"], passed=sum(1 for entry in checks if entry["passed"]),
                               total=len(checks), folder=report["folder"])

    def _closed(self, _result: object) -> None:
        if self._session is None:                       # else another was chosen while this one closed
            self._show_session(None)
            self._status_text.show("bgd_status_closed")
        self._overview.turn()

    # --- a batch over a data file ------------------------------------

    def _batch(self) -> None:
        """Ask for the actions, the data and the record, and run them beside whatever else the tab does."""
        if self._batch_op.busy:
            self._status_text.show("bgd_status_batch_busy")
            return
        dialog = BatchDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.asked.connect(self._start_batch)
        dialog.open()

    def _start_batch(self, settings: Dict[str, Any]) -> None:
        self._batch_stop, self._batch_progress = StopToken(), [0, 0]
        if self._batch_op.run(functools.partial(run_batch, settings, self._mode.currentData(), self._batch_stop,
                                                self._batch_progress),
                              on_done=self._batch_done, on_error=self._batch_failed):
            self._batch_label.show()
            self._batch_text.show("bgd_status_batch_started")

    def _stop_batch(self) -> None:
        if self._batch_op.busy:
            self._batch_stop.stop("stopped from the Background Desktop tab")
        else:
            self._status_text.show("bgd_status_batch_none")

    def _show_progress(self) -> None:
        done, of = self._batch_progress
        if self._batch_op.busy and done:
            self._batch_text.show("bgd_status_batch", done=done, total=of)

    def _batch_done(self, report: Dict[str, Any]) -> None:
        self._batch_label.show()
        if report["success"]:
            self._batch_text.show("bgd_status_batch_passed", total=report["total"])
            return
        self._batch_text.show("bgd_status_batch_failed", failed=report["failed"], total=report["total"],
                              record=report["record_path"] or "-")
        self._controls.clear()
        for entry in report["results"]:
            if not entry["passed"]:
                self._controls.addItem(QListWidgetItem(f"{entry['row']}: {entry['error']}"))

    def _batch_failed(self, error: object) -> None:
        self._batch_label.show()
        if isinstance(error, ExecutionStopped):
            self._batch_text.show("bgd_status_batch_stopped", done=self._batch_progress[0])
        else:
            self._batch_text.show_joined("bgd_status_error", error)
