"""Shared helpers for the remote-desktop GUI panels."""
import functools
import inspect
import ssl
import weakref
from typing import Any, Callable, Optional

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QKeyEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QLayout, QVBoxLayout, QWidget

from je_auto_control.gui.language_wrapper.multi_language_wrapper import (
    language_wrapper,
)


def _t(key: str) -> str:
    """Translate ``key`` via the GUI's language wrapper."""
    return language_wrapper.translate(key, key)


def _qt_button_name(button: Qt.MouseButton) -> Optional[str]:
    """Map a Qt mouse button to the AC button name used by the wrappers."""
    if button == Qt.MouseButton.LeftButton:
        return "mouse_left"
    if button == Qt.MouseButton.RightButton:
        return "mouse_right"
    if button == Qt.MouseButton.MiddleButton:
        return "mouse_middle"
    return None


_QT_KEY_TO_AC = {
    Qt.Key.Key_Up: "up",
    Qt.Key.Key_Down: "down",
    Qt.Key.Key_Left: "left",
    Qt.Key.Key_Right: "right",
    Qt.Key.Key_Return: "return",
    Qt.Key.Key_Enter: "return",
    Qt.Key.Key_Escape: "escape",
    Qt.Key.Key_Tab: "tab",
    Qt.Key.Key_Backspace: "back",
    Qt.Key.Key_Space: "space",
    Qt.Key.Key_Delete: "delete",
    Qt.Key.Key_Home: "home",
    Qt.Key.Key_End: "end",
    Qt.Key.Key_Insert: "insert",
    Qt.Key.Key_Shift: "shift",
    Qt.Key.Key_Control: "control",
    Qt.Key.Key_Alt: "menu",
    Qt.Key.Key_PageUp: "prior",
    Qt.Key.Key_PageDown: "next",
}
for _i in range(1, 13):
    _QT_KEY_TO_AC[getattr(Qt.Key, f"Key_F{_i}")] = f"f{_i}"


def _key_event_to_ac(event: QKeyEvent) -> Optional[str]:
    """Return the AC keycode for ``event``, or ``None`` if unmappable.

    With Ctrl held the text of a letter is a control character (Ctrl+C is
    ``\\x03``), so the key itself is sent: as typed text it did nothing on the host.
    """
    mapped = _QT_KEY_TO_AC.get(Qt.Key(event.key()))
    if mapped is not None:
        return mapped
    text = event.text()
    if len(text) == 1 and text.isprintable():
        return text
    if 0x21 <= event.key() <= 0x7e:         # Qt's codes for the printable ASCII keys
        return chr(event.key()).lower()
    return None


def _scroll_amount(angle_delta: int) -> int:
    """Return ``+1`` / ``-1`` / ``0`` for a Qt wheel ``angleDelta`` value."""
    if angle_delta > 0:
        return 1
    if angle_delta < 0:
        return -1
    return 0


def wire_remote_input(window: Any, send: Callable[[dict[str, Any]], None]) -> None:
    """Forward a remote screen window's mouse and keyboard signals to ``send``.

    Every viewer that opens a ``RemoteScreenWindow`` wires it here, so one
    cannot drift from another: the Quick Connect popup wired none of them,
    and its remote screen ignored every click and key.

    A bound-method ``send`` is held weakly. Held strongly, the connections
    kept the window's owner alive until the window's own deferred delete
    released it, and deleting the owner from inside that delete aborted the
    process.
    """
    sink = weakref.WeakMethod(send) if inspect.ismethod(send) else (lambda: send)

    def forward(*actions: dict[str, Any]) -> None:
        target = sink()
        if target is None:
            return
        for action in actions:
            target(action)

    window.mouse_moved.connect(lambda x, y: forward({"action": "mouse_move", "x": x, "y": y}))
    window.mouse_pressed.connect(lambda x, y, button: forward(
        {"action": "mouse_move", "x": x, "y": y}, {"action": "mouse_press", "button": button}))
    window.mouse_released.connect(lambda _x, _y, button: forward({"action": "mouse_release", "button": button}))
    window.mouse_scrolled.connect(
        lambda x, y, amount: forward({"action": "mouse_scroll", "x": x, "y": y, "amount": amount}))
    window.key_pressed.connect(lambda key: forward({"action": "key_press", "keycode": key}))
    window.key_released.connect(lambda key: forward({"action": "key_release", "keycode": key}))
    window.type_text.connect(lambda text: forward({"action": "type", "text": text}))


def _read_import_entries(path: str, key: str) -> list[dict[str, Any]]:
    """The object entries of an exported JSON file: ``{key: [...]}`` or a bare list.

    It reads the file, so the panels call it on a worker, never in a slot.

    Raises ``OSError`` or ``ValueError`` for a file that cannot be read or has
    another shape. A binary file raised ``UnicodeDecodeError``, ``{key: 5}`` a
    ``TypeError`` and deep nesting ``RecursionError`` out of the import slots.
    """
    import json
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except RecursionError as error:
        raise ValueError(f"{path}: nested too deeply") from error
    entries = data.get(key) if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ValueError(f"{path}: expected a list under {key!r}")
    return [entry for entry in entries if isinstance(entry, dict)]


def _write_json_file(path: str, data: Any) -> None:
    """Worker thread: write ``data`` to ``path`` as indented UTF-8 JSON (an export)."""
    import json
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)


def _build_verifying_client_context() -> ssl.SSLContext:
    """TLS client context with full hostname + cert verification enabled.

    It trusts nothing yet: reading the system's CA store can take seconds, so
    a connect hands :func:`load_default_trust` to its worker, which runs it
    before the viewer dials.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def load_default_trust(ctx: ssl.SSLContext) -> None:
    """Worker thread: load the system's CA certificates into a context from :func:`_build_verifying_client_context`."""
    ctx.load_default_certs()


def trust_loader(ctx: Optional[ssl.SSLContext]) -> Optional[Callable[[], None]]:
    """What a connect's worker runs before dialling with ``ctx``: the CA load a verifying context needs, or nothing."""
    if ctx is None or ctx.verify_mode != ssl.CERT_REQUIRED:
        return None
    return functools.partial(load_default_trust, ctx)


def _build_insecure_client_context() -> ssl.SSLContext:
    """Opt-in self-signed loopback context — verification intentionally off.

    Triggered only when the user ticks 'Skip cert verification' on the
    Viewer panel; meant for self-signed dev / LAN hosts where the user
    has already pinned the host out-of-band (token + 9-digit Host ID).
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # NOSONAR S5527  # opt-in self-signed
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # NOSONAR S4830  # opt-in self-signed
    return ctx


_LAMP_STATES = frozenset({"stopped", "starting", "running", "idle", "connecting", "live", "error"})


class _StatusBadge(QLabel):
    """A lamp and a few words for the current host / viewer state; the theme colours both.

    The lamp is hollow while nothing is connected and filled otherwise, so the
    state does not rest on colour alone.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusLamp")
        self.setContentsMargins(20, 4, 4, 4)
        self.setMinimumWidth(96)
        self.set_state("stopped", "")

    def set_state(self, state: str, text: str) -> None:
        """Show ``text`` beside a lamp for ``state``; an unknown state reads as stopped."""
        self.setProperty("state", state if state in _LAMP_STATES else "stopped")
        self.style().unpolish(self)
        self.style().polish(self)
        self.setText(text)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802  # reason: Qt override
        """Draw the words, then the lamp in their colour."""
        super().paintEvent(event)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            colour = self.palette().color(self.foregroundRole())
            painter.setPen(colour)
            lit = self.property("state") not in ("stopped", "idle")
            painter.setBrush(colour if lit else Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(8, self.height() / 2), 4.5, 4.5)
        finally:
            painter.end()


class _CollapsibleSection(QGroupBox):
    """``QGroupBox`` with a checkable header that hides/shows its body.

    Collapsed, it shrinks to its title: the layout margins and the box's
    bottom padding go too, or the card kept an empty strip under the title.
    """

    def __init__(self, title: str = "",
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(title, parent)
        self.setCheckable(True)
        self.setChecked(False)
        self._body = QWidget(self)
        self._body.setProperty("role", "bare")
        self._outer = QVBoxLayout(self)
        self._outer.addWidget(self._body)
        self.toggled.connect(self._show_body)
        self._show_body(False)

    @property
    def body(self) -> QWidget:
        return self._body

    def set_body_layout(self, layout: QLayout) -> None:
        self._body.setLayout(layout)

    def adopt(self, inner: QGroupBox) -> None:
        """Make ``inner`` the body, without its own frame and title: the section already shows both."""
        inner.setTitle("")
        inner.setStyleSheet(
            "QGroupBox { border: none; margin: 0px; padding: 0px; background: transparent; }")
        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.addWidget(inner)
        self.set_body_layout(body)

    def minimumSizeHint(self) -> QSize:  # noqa: N802  # reason: Qt override
        """Collapsed, only the padding that holds the title.

        The style sheet's hint adds the title's height on top of a top padding
        that already contains the title, which alone left a strip below it.
        """
        hint = super().minimumSizeHint()
        if not self.isChecked():
            margins = self.contentsMargins()
            hint.setHeight(margins.top() + margins.bottom())
        return hint

    def _show_body(self, shown: bool) -> None:
        self._body.setVisible(shown)
        self._outer.setContentsMargins(0, 4 if shown else 0, 0, 0)
        self.setProperty("collapsed", not shown)
        self.style().unpolish(self)
        self.style().polish(self)


def _row(field: QWidget, *extras: QWidget) -> QHBoxLayout:
    """``field`` taking the width, followed by its buttons at their natural size (one form row)."""
    row = QHBoxLayout()
    row.addWidget(field, 1)
    for extra in extras:
        row.addWidget(extra)
    return row


def _pane(label: QLabel, field: QWidget) -> QWidget:
    """A caption over its field, as one part of a side-by-side pair."""
    pane = QWidget()
    pane.setProperty("role", "bare")
    layout = QVBoxLayout(pane)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(label)
    layout.addWidget(field, 1)
    return pane


def displaced_notifier(panel: Any) -> Callable[[str, str], None]:
    """Return the registry ``on_displaced`` callback for ``panel``.

    The registry calls it on whichever thread replaced the panel's host or
    viewer - an executor or MCP thread as easily as the GUI thread - and may
    do so long after the panel is gone. It emits ``panel._displaced(slot,
    by)``, which Qt queues to the GUI thread when the caller is another one,
    holds the panel only weakly, and does nothing once it is destroyed.
    """
    ref = weakref.ref(panel)

    def notify(slot: str, by: str) -> None:
        target = ref()
        if target is None:
            return
        try:
            target._displaced.emit(slot, by)  # noqa: SLF001  # reason: the panel's own signal
        except RuntimeError:
            # The Qt object was deleted while Python still held the wrapper.
            return

    return notify


def _short_fp(fp: Optional[str]) -> str:
    if not fp:
        return ""
    fp = str(fp)
    return fp[:16] + ("..." if len(fp) > 16 else "")


def _iso_to_epoch(value: Optional[str]) -> float:
    """Parse ISO; return Unix epoch (or 0 if invalid).

    A naive value is read as UTC: through local time, Windows raised
    ``OSError`` for any date before 1970, out of the address book's sort.
    """
    if not value:
        return 0.0
    from datetime import datetime, timezone
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return 0.0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _format_short_time(value: Optional[str]) -> str:
    if not value:
        return ""
    from datetime import datetime
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%m-%d %H:%M")
    # astimezone() raises OSError on Windows for a date before 1970.
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def _format_last_seen(value: Optional[str]) -> str:
    if not value:
        return ""
    # Stored as ISO 8601 (UTC); render as local-readable "YYYY-MM-DD HH:MM"
    from datetime import datetime
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        return str(value)

