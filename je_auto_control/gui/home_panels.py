"""The top of the home page: where to start, the scripts used last, and what works in the background."""
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QVBoxLayout, QWidget

from je_auto_control.gui.adaptive.glyphs import glyph_icon
from je_auto_control.gui.adaptive.responsive import ResponsiveBox
from je_auto_control.gui.adaptive.surfaces import set_role
from je_auto_control.gui.engine_switches import ENGINE_KEYS, EngineSwitches
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper

#: ``(what is asked for, glyph, label key, English label)``. The first three open that tab;
#: ``open_script`` asks for a file first.
_STARTS: Tuple[Tuple[str, str, str, str], ...] = (
    ("record", "record", "home_start_record", "Record what I do"),
    ("script_builder", "blocks", "home_start_build", "Build a script step by step"),
    ("open_script", "play", "home_start_open", "Open a script file…"),
    ("remote_desktop", "monitor", "home_start_remote", "Connect to another computer"),
)
#: Scripts listed on the page; File > Open Recent has them all.
RECENT_SHOWN = 4
#: Below this width the three panels stand one above the other.
_STACK_BELOW = 660


def _t(key: str, default: str) -> str:
    return language_wrapper.translate(key, default)


class _Panel(QWidget):
    """A titled column with no box of its own; the feature cards below are the boxes."""

    def __init__(self, title_key: str, title: str) -> None:
        super().__init__()
        self.setProperty("role", "bare")
        self._title_key, self._title_default = title_key, title
        self.title = QLabel()
        set_role(self.title, "sectionTitle")
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(2)
        self.rows.addWidget(self.title)
        self.retranslate()

    def retranslate(self) -> None:
        """Re-read the title."""
        self.title.setText(_t(self._title_key, self._title_default))


def _link_row(name: str = "HomeLink") -> QPushButton:
    button = QPushButton()
    button.setObjectName(name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


class StartPanel(_Panel):
    """The four things most sessions begin with."""

    chosen = Signal(str)

    def __init__(self) -> None:
        self.buttons: Dict[str, QPushButton] = {}
        super().__init__("home_start_title", "Start")
        for what, _glyph, _key, _default in _STARTS:
            button = _link_row()
            button.setProperty("start", what)
            button.clicked.connect(self._clicked)
            self.rows.addWidget(button)
            self.buttons[what] = button
        self.rows.addStretch(1)
        self.retranslate()

    def _clicked(self) -> None:
        button = self.sender()
        if isinstance(button, QPushButton):
            self.chosen.emit(str(button.property("start")))

    def set_glyph_colour(self, colour: str) -> None:
        """Redraw the icons in ``colour``."""
        for what, glyph, _key, _default in _STARTS:
            self.buttons[what].setIcon(glyph_icon(glyph, colour))

    def retranslate(self) -> None:
        """Re-read the title and the labels."""
        super().retranslate()
        for what, _glyph, key, default in _STARTS:
            if what in self.buttons:
                self.buttons[what].setText(_t(key, default))


class RecentPanel(_Panel):
    """The scripts opened or saved last."""

    chosen = Signal(str)

    def __init__(self) -> None:
        self.paths: List[str] = []
        self.buttons: List[QPushButton] = []
        self.empty = QLabel()
        super().__init__("home_recent_title", "Recent scripts")
        self.empty.setWordWrap(True)
        set_role(self.empty, "hint")
        self.rows.addWidget(self.empty)
        self.rows.addStretch(1)

    def set_paths(self, paths: Sequence[str]) -> None:
        """List ``paths``, newest first."""
        self.paths = list(paths)[:RECENT_SHOWN]
        while len(self.buttons) < len(self.paths):
            button = _link_row()
            button.clicked.connect(self._clicked)
            self.rows.insertWidget(1 + len(self.buttons), button)
            self.buttons.append(button)
        for index, button in enumerate(self.buttons):
            button.setVisible(index < len(self.paths))
            if index < len(self.paths):
                path = Path(self.paths[index])
                # Two scripts of the same name are told apart by their folder.
                same = [other for other in self.paths if Path(other).name == path.name]
                name = path.name if len(same) == 1 else f"{path.parent.name}/{path.name}"
                button.setText(name if len(name) <= 40 else f"{name[:22]}…{name[-17:]}")
                button.setToolTip(str(path))
        self.empty.setVisible(not self.paths)

    def _clicked(self) -> None:
        button = self.sender()
        if isinstance(button, QPushButton) and button in self.buttons:
            self.chosen.emit(self.paths[self.buttons.index(button)])

    def retranslate(self) -> None:
        """Re-read the title and the empty text."""
        super().retranslate()
        self.empty.setText(_t("home_recent_empty", "Scripts you open or save are listed here."))


class EnginePanel(_Panel):
    """A switch per background engine."""

    def __init__(self) -> None:
        self.switches: Dict[str, QCheckBox] = {}
        self._engines: Optional[EngineSwitches] = None
        super().__init__("home_engines_title", "Working in the background")
        for key in ENGINE_KEYS:
            box = QCheckBox()
            box.setProperty("engine", key)
            box.setMinimumHeight(26)                # as far apart as the links beside them
            box.clicked.connect(self._clicked)
            self.rows.addWidget(box)
            self.switches[key] = box
        self.rows.addStretch(1)
        self.retranslate()

    def bind(self, engines: EngineSwitches) -> None:
        """Follow ``engines``."""
        self._engines = engines
        engines.changed.connect(self.refresh)
        self.refresh()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802  # reason: Qt override
        """An engine's own page may have switched it while the home page was out of sight."""
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        """Show which engines work now."""
        if self._engines is None:
            return
        for key, box in self.switches.items():
            box.setChecked(self._engines.running(key))
            box.setEnabled(not self._engines.busy(key))

    def _clicked(self, checked: bool) -> None:
        box = self.sender()
        if isinstance(box, QCheckBox) and self._engines is not None:
            self._engines.switch(str(box.property("engine")), checked)
            self.refresh()

    def retranslate(self) -> None:
        """Re-read the title and the engines' names."""
        super().retranslate()
        for key, box in self.switches.items():
            box.setText(_t(f"home_engine_{key}", key.title()))


class HomePanels(ResponsiveBox):
    """The three panels side by side, or one above the other in a narrow window."""

    def __init__(self) -> None:
        self.start, self.recent, self.engines = StartPanel(), RecentPanel(), EnginePanel()
        super().__init__(self.start, self.recent, self.engines, stack_below=_STACK_BELOW, spacing=24)

    def retranslate(self) -> None:
        """Re-read every text."""
        for panel in (self.start, self.recent, self.engines):
            panel.retranslate()


__all__ = ["EnginePanel", "HomePanels", "RECENT_SHOWN", "RecentPanel", "StartPanel"]
