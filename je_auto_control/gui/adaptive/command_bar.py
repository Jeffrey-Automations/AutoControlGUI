"""A page's commands as a row of buttons above it: the main one filled, the rest quiet.

The Actions menu alone hid what a page can do: nothing on the page said that it
had commands at all. The bar shows the same ``(label_key, handler)`` pairs the
menu does. It belongs to the workspace, not to the page, so a page still holds
only inputs, tables and results. What does not fit the width goes under *More*.
"""
from typing import Any, Callable, Collection, List, Optional, Sequence, Tuple

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QMenu, QPushButton, QWidget

from je_auto_control.gui._i18n_helpers import caption
from je_auto_control.gui.adaptive.surfaces import PAGE_MARGIN, set_role
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper

Command = Tuple[str, Callable[[], Any]]

#: Most commands shown as buttons, however wide the bar; a longer row reads as a wall.
MAX_SHOWN = 6
#: Property naming the command an icon inside an input field runs (see ``field_commands``).
COMMAND_KEY = "commandKey"
#: What the window's own Stop button does; a second one beside it says nothing new.
WINDOW_COMMANDS = frozenset({"task_stop"})


def inline_commands(page: QWidget) -> Collection[str]:
    """The commands ``page`` already offers inside its input fields."""
    return {str(action.property(COMMAND_KEY)) for action in page.findChildren(QAction)
            if action.property(COMMAND_KEY)}


class CommandBar(QWidget):
    """One row of command buttons, laid out for whatever width it is given."""

    #: The bar gained or lost its commands, or its height changed.
    resized = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("CommandBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._commands: List[Command] = []
        self.buttons: List[QPushButton] = []
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(PAGE_MARGIN, 8, PAGE_MARGIN, 8)
        self._layout.setSpacing(8)
        self.more = QPushButton(self)
        self.more.setObjectName("CommandMore")
        self.more.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._menu = QMenu(self.more)
        self._menu.triggered.connect(self._on_menu)
        self.more.setMenu(self._menu)
        self._layout.addWidget(self.more)
        self._layout.addStretch(1)
        self.hide()

    @property
    def has_commands(self) -> bool:
        """Whether there is anything to show."""
        return bool(self._commands)

    def commands(self) -> List[Command]:
        """The commands in the order shown, the main one first."""
        return list(self._commands)

    def set_commands(self, commands: Sequence[Command], primary: str = "",
                     hidden: Collection[str] = ()) -> None:
        """Show ``commands``, the one keyed ``primary`` (else the first) filled and leading; skip ``hidden`` ones."""
        # Sorting keeps the declared order behind the main command; with no such key the first one leads.
        ordered = sorted((command for command in commands if command[0] not in hidden),
                         key=lambda command: command[0] != primary)
        same_labels = [key for key, _ in ordered] == [key for key, _ in self._commands]
        self._commands = ordered
        if same_labels:
            return                      # the handlers may be new ones; the buttons look theirs up when pressed
        self._rebuild()
        self.resized.emit()

    def _rebuild(self) -> None:
        for button in self.buttons:
            self._layout.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons = []
        for index in range(min(len(self._commands), MAX_SHOWN)):
            button = QPushButton(self)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)      # a click must not take the cursor out of a field
            button.setAutoDefault(False)
            if index == 0:
                set_role(button, "primary")
            button.clicked.connect(self._on_clicked)
            self._layout.insertWidget(index, button)
            self.buttons.append(button)
        self.retranslate()

    def retranslate(self) -> None:
        """Re-read every label in the active language."""
        translate = language_wrapper.translate
        self.more.setText(translate("command_bar_more", "More"))
        for index, (button, (key, _handler)) in enumerate(zip(self.buttons, self._commands)):
            label = translate(key, key)
            button.setText(caption(label))
            button.setToolTip(translate("command_bar_primary_hint", "{command} (Ctrl+Enter)").format(command=label)
                              if index == 0 else "")
        self._arrange()

    def _fitting(self, width: int) -> int:
        """How many buttons fit ``width`` beside *More*, which is only needed when some do not."""
        margins, gap = self._layout.contentsMargins(), self._layout.spacing()
        room = width - margins.left() - margins.right()
        widths = [button.sizeHint().width() for button in self.buttons]
        count = len(widths)
        while count > 1:
            needed = sum(widths[:count]) + gap * (count - 1)
            if count < len(self._commands):
                needed += gap + self.more.sizeHint().width()
            if needed <= room:
                break
            count -= 1
        return count

    def _arrange(self) -> None:
        count = self._fitting(self.width())
        for index, button in enumerate(self.buttons):
            button.setVisible(index < count)
        rest = self._commands[count:]
        self.more.setVisible(bool(rest))
        if [action.data() for action in self._menu.actions()] == [key for key, _ in rest] and not self._stale():
            return
        self._menu.clear()
        for key, _handler in rest:
            self._menu.addAction(caption(language_wrapper.translate(key, key))).setData(key)

    def _stale(self) -> bool:
        """Whether the menu's labels are in another language than the active one."""
        return any(action.text() != caption(language_wrapper.translate(action.data(), action.data()))
                   for action in self._menu.actions())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802  # reason: Qt override
        """Move commands between the row and *More* as the width changes."""
        super().resizeEvent(event)
        self._arrange()

    def minimumSizeHint(self) -> QSize:  # noqa: N802  # reason: Qt override
        """Ask for no more width than the main command and *More* take."""
        hint = super().minimumSizeHint()
        first = self.buttons[0].sizeHint().width() if self.buttons else 0
        hint.setWidth(min(hint.width(), first + self.more.sizeHint().width() + 3 * self._layout.spacing()))
        return hint

    def _on_clicked(self) -> None:
        button = self.sender()
        if isinstance(button, QPushButton) and button in self.buttons:
            self._commands[self.buttons.index(button)][1]()

    def _on_menu(self, action: QAction) -> None:
        self.run(str(action.data()))

    def run(self, key: str) -> bool:
        """Run the command keyed ``key``; ``False`` when the bar has none."""
        handler = next((handler for name, handler in self._commands if name == key), None)
        if handler is None:
            return False
        handler()
        return True

    def run_primary(self) -> bool:
        """Run the main command (Ctrl+Enter); ``False`` when there are no commands."""
        if not self._commands:
            return False
        self._commands[0][1]()
        return True


__all__ = ["COMMAND_KEY", "Command", "CommandBar", "MAX_SHOWN", "WINDOW_COMMANDS", "inline_commands"]
