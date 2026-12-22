"""Media Checks tab: audio activity and video motion assertions.

Thin wrapper over :func:`je_auto_control.assert_audio_activity` and
:func:`je_auto_control.assert_video_changes`. The audio check records for its
whole duration and the video check decodes the file, so both run off the GUI
thread, one at a time.
"""
import functools
from typing import Any, Callable, Optional

from PySide6.QtWidgets import (
    QCheckBox, QDoubleSpinBox, QFileDialog, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from je_auto_control.gui._dispose import release_resources
from je_auto_control.gui._i18n_helpers import TranslatableMixin
from je_auto_control.gui._tab_task import TabTask
from je_auto_control.gui.adaptive.flow_layout import field_pair, flow_of
from je_auto_control.gui.adaptive.surfaces import Card
from je_auto_control.gui.language_wrapper.multi_language_wrapper import (
    language_wrapper,
)
import je_auto_control as ac


def _t(key: str) -> str:
    return language_wrapper.translate(key, key)


def _check_audio(options: dict[str, Any]) -> Any:
    """Worker thread: record and measure."""
    return ac.assert_audio_activity(raise_on_fail=False, **options)


def _check_video(path: str, options: dict[str, Any]) -> Any:
    """Worker thread: decode the file and measure."""
    return ac.assert_video_changes(path, raise_on_fail=False, **options)


class MediaChecksTab(TranslatableMixin, QWidget):
    """Run a single audio or video media assertion and show the result."""

    #: Commands shown as an icon inside the field they fill.
    FIELD_COMMANDS = {"media_video_browse": "_video_path"}

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tr_init()
        self._audio_duration = QDoubleSpinBox()
        self._audio_duration.setRange(0.1, 60.0)
        self._audio_duration.setValue(1.0)
        self._audio_threshold = QDoubleSpinBox()
        self._audio_threshold.setDecimals(4)
        self._audio_threshold.setRange(0.0, 1.0)
        self._audio_threshold.setValue(0.01)
        self._audio_expect = self._tr(QCheckBox(), "media_audio_expect")
        self._audio_expect.setChecked(True)
        self._video_path = QLineEdit()
        self._video_threshold = QDoubleSpinBox()
        self._video_threshold.setRange(0.0, 255.0)
        self._video_threshold.setValue(1.0)
        self._video_expect = self._tr(QCheckBox(), "media_video_expect")
        self._video_expect.setChecked(True)
        self._result = QLabel()
        self._result_text = self._keyed(self._result)
        self._result.setWordWrap(True)
        self._runs = TabTask(self)
        self._runs.result.connect(self._show_result)
        self._runs.error.connect(self._show_error)
        self._build_layout()

    def _build_layout(self) -> None:
        # Audio/video check and browse commands run from the Actions menu;
        # the tab keeps only the inputs and the result label.
        root = QVBoxLayout(self)
        root.setSpacing(12)
        audio = Card("media_audio_label")
        audio.add(flow_of(field_pair(self._tr(QLabel(), "media_audio_duration"), self._audio_duration),
                          field_pair(self._tr(QLabel(), "media_audio_threshold"), self._audio_threshold),
                          self._audio_expect))
        root.addWidget(audio)

        video = Card("media_video_label")
        video.add(field_pair(self._tr(QLabel(), "media_video_path"), self._video_path))
        video.add(flow_of(field_pair(self._tr(QLabel(), "media_video_threshold"), self._video_threshold),
                          self._video_expect))
        root.addWidget(video)

        root.addWidget(self._result)
        root.addStretch()

    def dispose(self) -> None:
        """Release what the tab holds beyond its widgets: the command still running in the background.

        A script run is stopped; other work cannot be interrupted, so it runs to its end and its
        result is dropped. Called by ``close_tab(key, release=True)``; safe to call twice.
        """
        release_resources(self)

    def menu_actions(self) -> list[tuple[str, Callable[[], None]]]:
        """Expose tab commands to the window-level Actions menu."""
        return [
            ("media_audio_run", self._on_audio),
            ("media_video_browse", self._on_browse),
            ("media_video_run", self._on_video),
        ]

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, _t("media_video_browse"))
        if path:
            self._video_path.setText(path)

    def _on_audio(self) -> None:
        options = {"duration_s": self._audio_duration.value(),
                   "threshold": self._audio_threshold.value(),
                   "expect_sound": self._audio_expect.isChecked()}
        self._start(functools.partial(_check_audio, options))

    def _on_video(self) -> None:
        options = {"threshold": self._video_threshold.value(),
                   "expect_motion": self._video_expect.isChecked()}
        self._start(functools.partial(_check_video, self._video_path.text().strip(), options))

    def _start(self, work: Any) -> None:
        if self._runs.start(work):
            self._result_text.show("task_running")

    def _show_error(self, error: object) -> None:
        self._result_text.show_plain(str(error))

    def _show_result(self, result: Any) -> None:
        self._result_text.show_plain(result.message)
