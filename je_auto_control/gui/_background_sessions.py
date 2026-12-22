"""The overview of the Background Desktop tab: every open session with a small picture, its state and its title.

It shows the desktops of this process, whoever opened them: the tab, a script or a batch. A timer runs while the
overview is on show and looks at one session after the other, a few pictures a second in all, however many are open.
Each session has a :class:`~je_auto_control.gui._slow_op.SlowOp` of its own, so a program that does not answer holds
up nobody's picture but its own.
"""
import base64
import functools
import time
from typing import Any, Dict, Optional

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent, QIcon, QPixmap, QShowEvent
from PySide6.QtWidgets import QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from je_auto_control.gui._i18n_helpers import TranslatableMixin
from je_auto_control.gui._qt_typed import decoded_image
from je_auto_control.gui._slow_op import SlowOp
from je_auto_control.gui.adaptive.surfaces import set_role
from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
from je_auto_control.utils.background_desktop import sessions
from je_auto_control.utils.exception.exceptions import AutoControlException

#: How often the list is brought up to date, and how many sessions are looked at in one such turn. Together they
#: bound the pictures taken (four a second) far below what the computer can take of several desktops (about 90).
TURN_MS = 500
LOOKS_PER_TURN = 2
#: A session is not looked at again sooner than this.
LOOK_AGAIN_S = 2.0
_PICTURE = QSize(200, 130)
#: The room of one session: a fixed grid, since a picture that arrives later does not move its neighbours.
_CELL = QSize(_PICTURE.width() + 24, _PICTURE.height() + 52)


class _Shown:
    """One session in the list: its item, the call that looks at it, and what was seen last."""

    def __init__(self, owner: QWidget, item: QListWidgetItem) -> None:
        self.item, self.op = item, SlowOp(owner)
        self.looked_at = float("-inf")
        #: What the list says of the session now, and what the last look at it found.
        self.listed: Dict[str, Any] = {}
        self.status, self.title = "ready", ""


class SessionsOverview(TranslatableMixin, QWidget):
    """Every open background desktop of this process; choosing one emits ``chosen`` with its name."""

    chosen = Signal(str)
    #: A session that was listed is not open any more.
    gone = Signal(str)
    #: The list was brought up to date.
    turned = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tr_init()
        self._shown: Dict[str, _Shown] = {}
        self._list = QListWidget()
        self._list.setViewMode(QListWidget.ViewMode.IconMode)
        self._list.setIconSize(_PICTURE)
        self._list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self._list.setMovement(QListWidget.Movement.Static)
        self._list.setGridSize(_CELL)
        self._list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._list.setMinimumHeight(_CELL.height() + 16)
        self._list.currentItemChanged.connect(self._item_chosen)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._list, stretch=1)
        hint = self._tr(QLabel(), "bgd_sessions_hint")
        hint.setWordWrap(True)
        set_role(hint, "hint")
        layout.addWidget(hint)
        self._timer = QTimer(self)
        self._timer.setInterval(TURN_MS)
        self._timer.timeout.connect(self.turn)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802  # reason: Qt override
        """Look at the sessions while the overview is on show."""
        super().showEvent(event)
        self._timer.start()
        self.turn()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802  # reason: Qt override
        """Leave the sessions alone while nobody sees the overview."""
        self._timer.stop()
        super().hideEvent(event)

    def stop(self) -> None:
        """Stop looking, for a tab that is being closed."""
        self._timer.stop()

    def retranslate(self) -> None:
        """Show every text again in the chosen language."""
        TranslatableMixin.retranslate(self)
        for name, shown in self._shown.items():
            self._describe(name, shown)

    def select(self, name: str) -> None:
        """Bring the list up to date and make ``name`` the chosen session, as a click on it would."""
        self._list_sessions()
        if name in self._shown:
            self._list.setCurrentItem(self._shown[name].item)

    def turn(self) -> None:
        """Bring the list up to date and look at the sessions whose turn it is, the longest unseen first."""
        self._list_sessions()
        now = time.monotonic()
        waiting = sorted((shown.looked_at, name) for name, shown in self._shown.items()
                         if not shown.op.busy and now - shown.looked_at >= LOOK_AGAIN_S)
        for _looked_at, name in waiting[:LOOKS_PER_TURN]:
            shown = self._shown[name]
            shown.looked_at = now
            shown.op.run(functools.partial(sessions.background_glance, name, _PICTURE.width()),
                         on_done=self._seen, on_error=self._not_seen, args=(name,))
        self.turned.emit()

    def _list_sessions(self) -> None:
        listed = {entry["session"]: entry for entry in sessions.list_background_desktops()}
        for name in [name for name in self._shown if name not in listed]:
            shown = self._shown.pop(name)
            # Qt would choose a neighbour instead, and the next command would go to a program nobody pointed at.
            blocked, chosen = self._list.blockSignals(True), self._list.currentItem() is shown.item
            self._list.takeItem(self._list.row(shown.item))
            if chosen:
                self._list.setCurrentRow(-1)
            self._list.blockSignals(blocked)
            shown.op.deleteLater()
            self.gone.emit(name)
        for name in listed:
            if name not in self._shown:
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, name)
                self._shown[name] = _Shown(self, item)
                blocked = self._list.blockSignals(True)      # the first item added would choose itself
                self._list.addItem(item)
                self._list.blockSignals(blocked)
            self._shown[name].listed = listed[name]
            self._describe(name, self._shown[name])

    def _describe(self, name: str, shown: _Shown) -> None:
        template = language_wrapper.translate("bgd_session_text", "{title}\n{status}, {running}")
        now = shown.listed["status"]
        status = shown.status if now == "ready" else now     # a window that does not answer keeps no call waiting
        running = sum(1 for entry in shown.listed["processes"] if entry["running"])
        text = template.format(title=shown.title or name, running=running,
                               status=language_wrapper.translate(f"bgd_session_{status}", status))
        if text != shown.item.text():
            shown.item.setText(text)
            shown.item.setToolTip(name)

    def _seen(self, name: str, seen: Dict[str, Any]) -> None:
        shown = self._shown.get(name)
        if shown is None:
            return
        shown.status = "ready" if seen["status"] == "busy" else seen["status"]
        shown.title = seen["title"] or shown.title           # not looked at: the last title and picture stay
        self._describe(name, shown)
        if seen["png_base64"]:
            image = decoded_image(base64.b64decode(seen["png_base64"]), "PNG")
            shown.item.setIcon(QIcon(QPixmap.fromImage(image)))

    def _not_seen(self, name: str, error: object) -> None:
        """A look that failed: a desktop closed meanwhile leaves the list by itself, a window that went is no news."""
        shown = self._shown.get(name)
        if shown is not None and not isinstance(error, AutoControlException):
            shown.item.setToolTip(f"{name}: {error!r}")

    def _item_chosen(self, item: Optional[QListWidgetItem], _before: Optional[QListWidgetItem]) -> None:
        if item is not None:
            self.chosen.emit(item.data(Qt.ItemDataRole.UserRole))
