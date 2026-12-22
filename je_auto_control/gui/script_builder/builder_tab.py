"""Composite widget that ties the step tree and form into a Script Builder tab.

Run executes the steps off the GUI thread as a stoppable executor run, one at
a time; Stop ends it at its next checkpoint. Load and Save read and write the
action file as a tab task of their own, one at a time.

Every secret-named field of a result (a freshly issued token, at any depth,
whatever the command) is masked in the result pane. The run reports each
command's result -- the ones inside a block too -- to a
:class:`OneTimeCollector`, which keeps what the pane masks, in memory. The
"one-time values" button hands those values to :class:`OneTimeValueDialog` --
once: the tab forgets them as it opens the dialog, when the next run starts
and when it is disposed. A run that was stopped or failed still offers what
it had issued by then.
"""
import copy
import functools
from contextlib import nullcontext
import json
from typing import Any, Callable, ContextManager, Dict, List, Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QFileDialog, QMenu, QMessageBox, QPushButton, QSplitter,
    QTextEdit, QToolButton, QVBoxLayout, QWidget,
)

from je_auto_control.gui._dispose import release_resources
from je_auto_control.gui.adaptive.flow_layout import FlowLayout, flow_of
from je_auto_control.gui.adaptive.surfaces import Card, set_role
from je_auto_control.gui._i18n_helpers import TranslatableMixin
from je_auto_control.gui.manual_run_controls import ManualRunControls, _requested_manual_run
from je_auto_control.gui._tab_task import TabTask, was_stopped
from je_auto_control.gui.language_wrapper.multi_language_wrapper import (
    language_wrapper,
)
from je_auto_control.gui.script_builder.command_schema import (
    CATEGORIES, COMMAND_SPECS, specs_in_category,
)
from je_auto_control.gui.script_builder.one_time_dialog import OneTimeValueDialog
from je_auto_control.gui.script_builder.step_form_view import StepFormView
from je_auto_control.gui.script_builder.step_list_view import StepTreeView
from je_auto_control.gui.script_builder.step_model import (
    OneTimeCollector, OneTimeValue, Step, actions_to_steps, displayable_record,
    load_action_file, save_action_file, steps_to_actions,
)
from je_auto_control.gui.workspace_session import script_files
from je_auto_control.utils.codegen.candidate_models import CandidateGenerationError, CandidateScript
from je_auto_control.utils.codegen.candidate_validation import validate_candidate_actions
from je_auto_control.utils.rbac.policy import authorize_command
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.config_sync.adapter_schema import validate_record
from je_auto_control.utils.executor.action_executor import execute_action


def _t(key: str) -> str:
    return language_wrapper.translate(key, key)


def _run_actions(actions: List[Any], collector: OneTimeCollector,
                 capture: Callable[[], ContextManager[object]] = nullcontext) -> object:
    """Worker thread: execute the built action list, reporting each result to ``collector``.

    ``capture`` is the history/journal capture the tab's controls asked for, read on the GUI thread.
    """
    with capture():
        return execute_action(actions, result_callback=collector.note)


def _save_file(path: str, steps: List[Any], extras: Optional[Dict[str, Any]]) -> str:
    """Worker thread: write the action file; return the path written."""
    save_action_file(path, steps, extras)
    return path


def _load_file(path: str) -> tuple[str, List[Any], Optional[Dict[str, Any]]]:
    """Worker thread: ``(path, steps, extras)`` of the action file at ``path``."""
    steps, extras = load_action_file(path)
    return path, steps, extras


def _button_group(buttons: Sequence[QWidget]) -> QWidget:
    """A bare container whose buttons wrap onto further lines when the row is too narrow."""
    group = QWidget()
    group.setProperty("role", "bare")
    flow = flow_of(*buttons, spacing=8)
    group.setLayout(flow)
    return group


class ScriptBuilderTab(TranslatableMixin, QWidget):
    """Visual editor for composing AC_* scripts."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tr_init()
        self._tree = StepTreeView()
        self._form = StepFormView()
        self._result = QTextEdit()
        self._result.setReadOnly(True)
        self._result.setMaximumHeight(140)
        self._add_btn: Optional[QToolButton] = None
        # The other top-level keys of a loaded {"auto_control": [...]} file,
        # written back on Save; None for a bare list.
        self._file_extras: Optional[Dict[str, Any]] = None
        self._source_path = "<script-builder>"
        self._capture = ManualRunControls()
        # The secrets of the last run, until they are revealed or the next run starts.
        self._one_time: List[OneTimeValue] = []
        # What the running (or last) run reported; emptied when its values are claimed.
        self._collector: Optional[OneTimeCollector] = None
        # The line of the result pane that says values are waiting, to replace once they are shown.
        self._available_line = ""
        self._reveal_btn = QPushButton()
        self._reveal_dialog: Optional[OneTimeValueDialog] = None
        self._runs = TabTask(self)
        self._runs.result.connect(self._show_run_result)
        self._runs.error.connect(self._show_run_error)
        self._files = TabTask(self)         # Load / Save: the action file is read or written
        self._files.result.connect(self._on_file_done)
        self._files.error.connect(self._on_file_failed)
        self._build_layout()
        self._wire_signals()

    def dispose(self) -> None:
        """Release what the tab holds beyond its widgets: the command still running in the background.

        A script run is stopped; other work cannot be interrupted, so it runs to its end and its
        result is dropped. Called by ``close_tab(key, release=True)``; safe to call twice.
        """
        release_resources(self, self._forget_one_time)

    def retranslate(self) -> None:
        TranslatableMixin.retranslate(self)
        self._capture.retranslate()
        self._tree.retranslate()
        if self._add_btn is not None:
            self._add_btn.setText(_t("sb_add_step"))
        if hasattr(self._form, "retranslate"):
            self._form.retranslate()

    def _build_layout(self) -> None:
        # The step list and the step form keep their user-resizable splitter;
        # each side may shrink small, so the page fits a compact window.
        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.addWidget(Card().add(self._build_toolbar()).add(self._capture))
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._tree)
        splitter.addWidget(self._form)
        splitter.setSizes([320, 480])
        root.addWidget(Card().add(splitter, stretch=1), stretch=1)
        root.addWidget(Card().add(self._result))

    def _build_toolbar(self) -> FlowLayout:
        """Two wrapping button groups: editing the steps, and the file and run commands."""
        edit_buttons: List[QWidget] = [self._add_button()]
        for key, handler in (
            ("sb_delete", self._on_delete),
            ("sb_up", self._move_up),
            ("sb_down", self._move_down),
        ):
            btn = self._tr(QPushButton(), key)
            btn.clicked.connect(handler)
            edit_buttons.append(btn)
        run_buttons: List[QWidget] = []
        for key, handler in (
            ("sb_load_json", self._on_load),
            ("sb_save_json", self._on_save),
            ("sb_run", self._on_run),
            ("task_stop", self._on_stop),
        ):
            btn = self._tr(QPushButton(), key)
            btn.clicked.connect(handler)
            if key == "sb_run":
                set_role(btn, "primary")
            run_buttons.append(btn)
        self._tr(self._reveal_btn, "sb_one_time_show")
        self._reveal_btn.setEnabled(False)
        self._reveal_btn.clicked.connect(self._on_reveal)
        run_buttons.append(self._reveal_btn)
        return flow_of(_button_group(edit_buttons), _button_group(run_buttons), spacing=16)

    def _add_button(self) -> QToolButton:
        button = QToolButton()
        button.setText(_t("sb_add_step"))
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        for category in CATEGORIES:
            submenu = menu.addMenu(category)
            for spec in specs_in_category(category):
                action = QAction(spec.label, submenu)
                # The command rides on the action and the slot is a method of this tab: a
                # lambda over ``self`` per action kept every tab alive until exit, where
                # Qt's teardown dropped the last reference and deleted it a second time.
                action.setData(spec.command)
                action.triggered.connect(self._on_add_action)
                submenu.addAction(action)
        button.setMenu(menu)
        self._add_btn = button
        return button

    def _move_up(self) -> None:
        self._tree.move_selected(-1)

    def _move_down(self) -> None:
        self._tree.move_selected(1)

    def _on_add_action(self) -> None:
        action = self.sender()
        command = action.data() if isinstance(action, QAction) else None
        if isinstance(command, str):
            self._add_step_from_command(command)

    def _wire_signals(self) -> None:
        self._tree.selected_step_changed.connect(self._form.load_step)
        self._form.step_changed.connect(self._tree.refresh_current_label)

    def _add_step_from_command(self, command: str) -> None:
        spec = COMMAND_SPECS.get(command)
        if spec is None:
            return
        defaults = {
            f.name: f.default for f in spec.fields
            if f.default is not None and not f.optional
        }
        step = Step(command=command, params=defaults)
        self._tree.add_step(step)

    def _on_delete(self) -> None:
        self._tree.remove_selected()
        self._form.load_step(None)

    def menu_actions(self) -> list[tuple[str, Callable[[], None]]]:
        """Open journal review through Actions; importing never calls Run."""
        return [("journal_candidate_open", self._open_journal_candidate)]

    def _open_journal_candidate(self) -> None:
        # pylint: disable-next=import-outside-toplevel  # reason: defer the optional review dialog until requested
        from je_auto_control.gui.journal_candidate_dialog import show_journal_candidate
        try:
            show_journal_candidate(self, steps_to_actions(self._tree.root_steps()),
                                      on_import=self._import_journal_candidate,
                                      current_actions=lambda: steps_to_actions(self._tree.root_steps()))
        except (AutoControlException, ValueError, TypeError) as error:
            QMessageBox.warning(self, _t("gui_error_title"), str(error))

    def _import_journal_candidate(self, candidate: CandidateScript) -> None:
        """Replace editor data explicitly with independent reviewed actions and source metadata."""
        authorize_command("AC_generate_candidate_from_log")
        if not candidate.actions:
            raise CandidateGenerationError("candidate has no replayable actions to import")
        validate_candidate_actions(candidate.actions)
        data = candidate.to_dict()
        self._tree.load_steps(actions_to_steps(data["actions"]))
        self._form.load_step(None)
        self._file_extras = {"journal_candidate": data["manifest"], "candidate_warnings": data["warnings"]}
        self._source_path = "<journal-candidate>"
        self._result.setPlainText(_t("journal_candidate_imported"))

    # pylint: disable-next=invalid-name  # reason: Qt override
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802  # reason: Qt override
        """Cancel owned review tasks as the editor closes."""
        # pylint: disable-next=import-outside-toplevel  # reason: avoid loading review UI during tab registration
        from je_auto_control.gui.journal_candidate_dialog import close_candidate_dialogs
        close_candidate_dialogs(self)
        super().closeEvent(event)

    def _on_save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, _t("sb_dialog_save"), "", "JSON (*.json)",
        )
        if path:
            # A copy: the worker must not see steps the editor changes meanwhile.
            self._start_file(functools.partial(_save_file, path, copy.deepcopy(self._tree.root_steps()),
                                               copy.deepcopy(self._file_extras)), "save")

    def _start_file(self, work: Callable[[], Any], tag: str) -> None:
        if not self._files.start(work, tag=tag):
            self._result.setPlainText(_t("task_busy"))
            return
        self._result.setPlainText(_t("task_running"))

    def _on_file_done(self, result: Any) -> None:
        if self._files.tag == "save":
            self._source_path = result
            self._result.setPlainText(_t("sb_saved").replace("{path}", str(result)))
            script_files().used.emit(str(result))
            return
        path, steps, extras = result
        self._file_extras = extras
        self._source_path = path
        self._tree.load_steps(steps)
        self._form.load_step(None)
        self._result.setPlainText(_t("sb_loaded").replace("{path}", str(path)))
        script_files().used.emit(str(path))

    def _on_file_failed(self, error: object) -> None:
        self._result.setPlainText("")
        QMessageBox.warning(self, _t("gui_error_title"), str(error))

    def import_sync_script(self, actions: list[object], source_path: str) -> None:
        """Explicitly replace editor data with one validated loaded native snapshot, without dispatching it."""
        authorize_command('AC_sync_profile_load')
        validate_record('scripts', 'loaded.json', {'actions': actions})
        self._tree.load_steps(actions_to_steps(actions))
        self._form.load_step(None)
        self._file_extras = None
        self._source_path = source_path
        self._result.setPlainText(_t('config_sync_script_opened'))

    def _on_load(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, _t("sb_dialog_load"), "", "JSON (*.json)",
        )
        if path:
            self._start_file(functools.partial(_load_file, path), "load")

    def _on_run(self) -> None:
        try:
            actions = steps_to_actions(self._tree.root_steps())
        except (AutoControlException, OSError, ValueError, TypeError,
                RuntimeError) as error:
            QMessageBox.warning(self, _t("gui_error_title"), str(error))
            return
        if not actions:
            QMessageBox.information(self, _t("gui_info_title"), _t("sb_no_steps"))
            return
        collector = OneTimeCollector()
        capture = _requested_manual_run(getattr(self, "_capture", None), source_id="gui.builder",
                                        script_path=getattr(self, "_source_path", "<script-builder>"))
        if not self._runs.start_script(functools.partial(_run_actions, actions, collector, capture)):
            self._result.setPlainText(_t("task_busy"))
            return
        self._forget_one_time()
        self._collector = collector
        self._result.setPlainText(_t("task_running"))

    def _on_stop(self) -> None:
        if self._runs.stop():
            self._result.setPlainText(_t("task_stopping"))

    def _show_run_result(self, result: object) -> None:
        # Masked first: a result may carry a token (AC_user_add, AC_jwt_encode, a lease...).
        self._show_with_one_time(
            [json.dumps(displayable_record(result), indent=2, default=str, ensure_ascii=False)])

    def _show_with_one_time(self, lines: Sequence[str]) -> None:
        """Fill the result pane with ``lines`` and say what the ended run left to reveal."""
        shown = [line for line in lines if line]
        collector, self._collector = self._collector, None
        self._one_time, truncated = collector.take() if collector is not None else ([], False)
        self._available_line = ""
        if self._one_time:
            self._available_line = _t("sb_one_time_available").format(count=len(self._one_time))
            shown.append(self._available_line)
        if truncated and collector is not None:
            shown.append(_t("sb_one_time_limit").format(limit=collector.limit))
        self._result.setPlainText("\n\n".join(shown))
        self._reveal_btn.setEnabled(bool(self._one_time))

    def _forget_one_time(self) -> None:
        """Drop the last run's secrets and close the dialog still showing them."""
        self._one_time = []
        self._collector = None
        self._available_line = ""
        self._reveal_btn.setEnabled(False)
        dialog, self._reveal_dialog = self._reveal_dialog, None
        if dialog is not None:
            dialog.forget()
            dialog.done(0)  # emits ``finished`` even when it was never shown

    def _take_one_time_dialog(self) -> Optional[OneTimeValueDialog]:
        """Build the reveal dialog for the pending values and forget them here; not shown yet."""
        if not self._one_time:
            return None
        values, self._one_time = self._one_time, []
        self._reveal_btn.setEnabled(False)
        self._mark_one_time_shown()
        dialog = OneTimeValueDialog(values, self)
        dialog.finished.connect(dialog.deleteLater)
        dialog.finished.connect(self._on_reveal_closed)
        self._reveal_dialog = dialog
        return dialog

    def _mark_one_time_shown(self) -> None:
        """Replace the pane's "values are available" line: they were shown and are gone."""
        line, self._available_line = self._available_line, ""
        text = self._result.toPlainText()
        if line and line in text:
            self._result.setPlainText(text.replace(line, _t("sb_one_time_shown")))

    def _on_reveal(self) -> None:
        dialog = self._take_one_time_dialog()
        if dialog is not None:
            dialog.open()  # window-modal without a nested event loop

    def _on_reveal_closed(self, _result: int = 0) -> None:
        self._reveal_dialog = None

    def _show_run_error(self, error: object) -> None:
        # A token issued before the stop or the failure exists; it is still offered.
        if was_stopped(error):
            self._show_with_one_time([_t("task_stopped")])
            return
        self._show_with_one_time([])
        QMessageBox.warning(self, _t("gui_error_title"), str(error))
