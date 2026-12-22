"""Configured application workspace preserving the embedded-widget entry point."""
from typing import Any, Dict

from PySide6.QtCore import Signal, QObject
from PySide6.QtGui import QKeyEvent, Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel

from je_auto_control.gui._i18n_helpers import TranslatableMixin
from je_auto_control.gui.tab_registry import TAB_SPECS, TabEntry, TabRegistry, lazy_factory
from je_auto_control.gui.workspace import WorkspaceShell

_TabEntry = TabEntry


class _WorkerSignals(QObject):
    finished = Signal(str)
    error = Signal(str)


class _RemoteDesktopUnavailable(TranslatableMixin, QWidget):
    """The tab shown in place of Remote Desktop when the optional ``webrtc`` extra is not installed."""

    def __init__(self, import_error: ImportError) -> None:
        super().__init__()
        message = QLabel()
        message.setWordWrap(True)
        message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._keyed(message).show("rd_unavailable_detail", error=repr(import_error))
        layout = QVBoxLayout(self)
        layout.addWidget(message)
        layout.addStretch()


class AutoControlGUIWidget(WorkspaceShell):
    """Configure the standard feature registry while preserving embedding APIs."""

    def __init__(self, parent: QWidget | None = None) -> None:
        self._tab_entries: list[TabEntry] = []
        super().__init__(TabRegistry(self._tab_entries), parent)
        own_tabs = self._own_tab_builders()
        for spec in TAB_SPECS:
            builder, actions = own_tabs.get(spec.key, (None, ()))
            self._add_tab(spec.key, spec.title_key,
                          builder or lazy_factory(spec.module, spec.class_name),
                          category=spec.category, default_visible=spec.default_visible, actions=actions,
                          primary=spec.primary)

    def _own_tab_builders(self) -> Dict[str, Any]:
        """Remote Desktop keeps its existing optional-dependency fallback."""
        return {"remote_desktop": (self._build_remote_desktop_tab, ())}

    @staticmethod
    def _build_remote_desktop_tab() -> QWidget:
        """Return the real remote-desktop tab, or a placeholder if the
        ``webrtc`` extra is not installed.

        Remote desktop relies on the optional ``webrtc`` extra (aiortc + PyAV);
        embedders such as PyBreeze install je_auto_control without it, so a
        failed import becomes a tab that says how to enable it.
        """
        try:
            from je_auto_control.gui.remote_desktop_tab import RemoteDesktopTab
        except ImportError as error:
            import_error: ImportError = error
        else:
            return RemoteDesktopTab()
        return _RemoteDesktopUnavailable(import_error)

    def open_script_file(self, path: str) -> None:
        """Load a JSON script into the Script Executor tab and focus it."""
        if self.activate_tab("script"):
            entry = self._find_entry("script")
            if entry is not None:
                entry.widget.load_script(path)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Ctrl+4 stops everything that runs, like the Stop button at the end of the tab bar."""
        if event.modifiers() == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_4:
            self.stop_running()
        else:
            super().keyPressEvent(event)
