"""OCR Reader tab: dump text in a region, or regex-search for matches.

Both commands grab the screen and run the OCR backend -- Tesseract as a
subprocess with no timeout, EasyOCR downloading its models on first use -- so
they go through the task controller instead of holding the GUI thread.
"""
import functools
import json
import re
from typing import Any, Callable, Optional

from PySide6.QtWidgets import (
    QFormLayout, QLabel, QLineEdit, QMessageBox,
    QTextEdit, QVBoxLayout, QWidget,
)

from je_auto_control.gui._dispose import release_resources
from je_auto_control.gui._i18n_helpers import TranslatableMixin
from je_auto_control.gui.adaptive.flow_layout import field_pair, flow_of
from je_auto_control.gui.adaptive.surfaces import Card, set_role
from je_auto_control.gui.language_wrapper.multi_language_wrapper import (
    language_wrapper,
)
from je_auto_control.gui.selector import open_region_selector
from je_auto_control.gui.tab_task_controller import CancellationToken, TaskHandle, task_controller
from je_auto_control.utils.ocr.ocr_engine import (
    TextMatch, find_text_regex, read_text_in_region,
)


def _t(key: str) -> str:
    return language_wrapper.translate(key, key)


def _matches_to_json(matches: list[TextMatch]) -> str:
    rows = [
        {
            "text": m.text, "x": m.x, "y": m.y,
            "width": m.width, "height": m.height,
            "confidence": m.confidence,
        }
        for m in matches
    ]
    return json.dumps(rows, indent=2, ensure_ascii=False)


class OCRReaderTab(TranslatableMixin, QWidget):
    """Drive headless OCR helpers (region dump + regex search) from the UI."""

    #: Commands shown as an icon inside the field they fill.
    FIELD_COMMANDS = {"ocr_pick_region": "_region"}

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tr_init()
        self._region = QLineEdit()
        self._lang = QLineEdit("eng")
        self._min_conf = QLineEdit("60")
        self._regex = QLineEdit()
        self._result = QTextEdit()
        self._result.setReadOnly(True)
        self._status = QLabel()
        self._status_text = self._keyed(self._status)
        self._task: Optional[TaskHandle] = None     # one read at a time
        self._title_key = "ocr_dump_region"
        self._apply_placeholders()
        self._build_layout()

    def retranslate(self) -> None:
        TranslatableMixin.retranslate(self)
        self._apply_placeholders()

    def _apply_placeholders(self) -> None:
        self._region.setPlaceholderText(_t("ocr_region_placeholder"))
        self._regex.setPlaceholderText(_t("ocr_regex_placeholder"))

    def _build_layout(self) -> None:
        # Pick/dump/find commands run from the Actions menu; the tab keeps
        # only the region/params/regex inputs, the results view, and status.
        root = QVBoxLayout(self)
        root.setSpacing(12)

        region_layout = QFormLayout()
        region_layout.addRow(self._tr(QLabel(), "ocr_region_label"), self._region)
        root.addWidget(Card("ocr_region_group").add(region_layout))

        params = Card()
        params.add(flow_of(field_pair(self._tr(QLabel(), "ocr_lang_label"), self._lang),
                           field_pair(self._tr(QLabel(), "ocr_min_conf_label"), self._min_conf)))
        params.add(field_pair(self._tr(QLabel(), "ocr_regex_label"), self._regex))
        root.addWidget(params)

        results = Card()
        results.add(self._tr(QLabel(), "ocr_results_label"))
        results.add(self._result, stretch=1)
        root.addWidget(results, stretch=1)
        self._status.setWordWrap(True)
        set_role(self._status, "hint")
        root.addWidget(self._status)

    def dispose(self) -> None:
        """Release what the tab holds beyond its widgets: the command still running in the background.

        A script run is stopped; other work cannot be interrupted, so it runs to its end and its
        result is dropped. Called by ``close_tab(key, release=True)``; safe to call twice.
        """
        release_resources(self)

    def menu_actions(self) -> list[tuple[str, Callable[[], None]]]:
        """Expose tab commands to the window-level Actions menu."""
        return [
            ("ocr_pick_region", self._on_pick_region),
            ("ocr_dump_region", self._on_dump),
            ("ocr_find_regex", self._on_find_regex),
        ]

    def _on_pick_region(self) -> None:
        region = open_region_selector(self)
        if region is None:
            return
        x, y, width, height = region
        self._region.setText(f"{x}, {y}, {width}, {height}")

    def _parse_region(self) -> Optional[list[int]]:
        text = self._region.text().strip()
        if not text:
            return None
        try:
            parts = [int(token.strip()) for token in text.split(",")]
        except ValueError as error:
            raise ValueError("ocr_region_invalid") from error
        if len(parts) != 4:
            raise ValueError("ocr_region_invalid")
        return parts

    def _parse_min_conf(self) -> float:
        text = self._min_conf.text().strip() or "0"
        try:
            return float(text)
        except ValueError as error:
            raise ValueError("ocr_min_conf_invalid") from error

    def _on_dump(self) -> None:
        self._run_ocr("ocr_dump_region", read_text_in_region, {})

    def _on_find_regex(self) -> None:
        pattern = self._regex.text().strip()
        if not pattern:
            self._status_text.show("ocr_regex_required")
            return
        try:
            compiled = re.compile(pattern)
        except re.error as error:
            self._status_text.show_joined("ocr_regex_invalid", error)
            return
        self._run_ocr("ocr_find_regex", find_text_regex, {"pattern": compiled})

    def _run_ocr(self, title_key: str, backend: Callable[..., list[TextMatch]], extra: dict[str, Any]) -> None:
        """Read the fields, then run ``backend`` off the GUI thread; one read at a time."""
        if self._task is not None:
            return
        try:
            options = {"region": self._parse_region(), "min_confidence": self._parse_min_conf(),
                       "lang": self._lang.text().strip() or "eng", **extra}
        except ValueError as error:         # its message is the catalogue key
            self._status_text.show(str(error))
            return
        self._title_key = title_key
        self._status_text.show("ocr_running")
        # The OCR backends take neither a timeout nor a cancel signal: a
        # cancelled read runs to its end and its matches are dropped.
        self._task = task_controller().submit(functools.partial(_call_backend, backend, options), owner=self)
        self._task.result.connect(self._show_matches)
        self._task.error.connect(self._show_error)
        self._task.finished.connect(self._on_task_finished)

    def _on_task_finished(self) -> None:
        self._task = None

    def _show_matches(self, matches: list[TextMatch]) -> None:
        self._result.setText(_matches_to_json(matches))
        self._status_text.show("ocr_match_count", n=len(matches))

    def _show_error(self, error: Exception) -> None:
        if isinstance(error, ValueError):
            self._status_text.show_plain(str(error))
            return
        self._status_text.clear()
        QMessageBox.warning(self, _t(self._title_key), str(error))


def _call_backend(backend: Callable[..., list[TextMatch]], options: dict[str, Any],
                  _token: CancellationToken) -> Any:
    """Worker thread: one OCR read with the options read from the tab."""
    return backend(**options)
