"""What this window remembers between runs: the scripts used last, the tabs left open, the language.

Kept beside the synced workspace preferences in the same settings file but
under ``local/``: which files and pages somebody had open belongs to this
machine and is never synchronised.
"""
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from PySide6.QtCore import QLocale, QObject, QSettings, Signal, Slot

from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper

_RECENT_KEY = "local/recent_scripts"
_TABS_KEY = "local/open_tabs"
_LANGUAGE_KEY = "local/language"
#: Most scripts remembered.
RECENT_LIMIT = 8


class _ScriptNotifier(QObject):
    """Announces action files the user opened or saved, on whichever page."""

    used = Signal(str)


_NOTIFIER: Optional[_ScriptNotifier] = None


def script_files() -> _ScriptNotifier:
    """The process-wide notifier: a page emits ``used`` with the path, each window's session remembers it."""
    global _NOTIFIER  # pylint: disable=global-statement  # reason: one GUI-thread notifier, made on first use
    if _NOTIFIER is None:
        _NOTIFIER = _ScriptNotifier()
    return _NOTIFIER


def startup_language(settings: QSettings, locale_name: Optional[str] = None) -> str:
    """The language to start in: the one chosen last, else the system's where it is translated, else English.

    ``locale_name`` (``"zh_TW"``) stands in for the system's own.
    """
    chosen = str(settings.value(_LANGUAGE_KEY) or "")
    if chosen in language_wrapper.available_languages:
        return chosen
    name = (locale_name if locale_name is not None else QLocale.system().name()).replace("-", "_").casefold()
    if name.startswith("zh"):
        traditional = any(part in name.split("_") for part in ("tw", "hk", "mo", "hant"))
        return "Traditional_Chinese" if traditional else "Simplified_Chinese"
    return "Japanese" if name.startswith("ja") else "English"


def _strings(value: object) -> List[str]:
    """A stored list, whichever way the ini backend handed it back (one entry comes back as a bare string)."""
    if isinstance(value, str):
        return [value] if value else []
    return [str(item) for item in value if item] if isinstance(value, (list, tuple)) else []


class WorkspaceSession(QObject):
    """The local memory of one window."""

    recent_changed = Signal()

    def __init__(self, settings: QSettings, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._settings = settings
        script_files().used.connect(self.note_script)

    def recent_scripts(self) -> List[str]:
        """The scripts used last, newest first, without those that no longer exist."""
        return [path for path in _strings(self._settings.value(_RECENT_KEY)) if Path(path).is_file()]

    @Slot(str)
    def note_script(self, path: str) -> None:
        """Remember that ``path`` was opened or saved."""
        try:
            entry = str(Path(path).resolve())
        except OSError:
            return
        kept = [known for known in _strings(self._settings.value(_RECENT_KEY)) if known != entry]
        self._settings.setValue(_RECENT_KEY, [entry, *kept][:RECENT_LIMIT])
        self.recent_changed.emit()

    def clear_recent(self) -> None:
        """Forget the scripts."""
        self._settings.remove(_RECENT_KEY)
        self.recent_changed.emit()

    def language(self) -> str:
        """The interface language chosen last, or ``""`` before the first choice."""
        return str(self._settings.value(_LANGUAGE_KEY) or "")

    def save_language(self, language: str) -> None:
        """Remember the interface language."""
        self._settings.setValue(_LANGUAGE_KEY, language)

    def open_tabs(self) -> Optional[Tuple[str, ...]]:
        """Keys of the tabs open when the window last closed; ``None`` before the first time."""
        if not self._settings.contains(_TABS_KEY):
            return None
        return tuple(_strings(self._settings.value(_TABS_KEY)))

    def save_tabs(self, keys: Iterable[str]) -> None:
        """Remember the open tabs."""
        self._settings.setValue(_TABS_KEY, list(keys))


__all__ = ["RECENT_LIMIT", "WorkspaceSession", "script_files", "startup_language"]
