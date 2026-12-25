"""The Background Desktop tab drives the headless sessions off the GUI thread and shows what they answer."""
import base64
import io
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from je_auto_control.utils.background_desktop import sessions  # noqa: E402


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _pump(app, predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    return predicate()


def _png(blank: bool) -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), (200, 200, 200) if blank else (0, 0, 0)).save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


@pytest.fixture
def fake_sessions(monkeypatch):
    calls = []
    windows = [{"window": 77, "title": "Target", "class_name": "X", "pid": 5, "rect": [0, 0, 60, 40]}]
    monkeypatch.setattr(sessions, "open_background_desktop",
                        lambda name=None, mode="hidden", wake=False:
                        calls.append(("open", mode, wake)) or {"session": "s1", "mode": mode})
    monkeypatch.setattr(sessions, "background_launch",
                        lambda session, argv, directory=None, chromium=False, electron=False, unmodified=False:
                        calls.append(("launch", argv, chromium, electron, unmodified)) or {"pid": 5})
    monkeypatch.setattr(sessions, "background_set_text",
                        lambda session, window, x, y, text: calls.append(("set_text", x, y, text)) or {})
    monkeypatch.setattr(sessions, "background_paste",
                        lambda session, window, text: calls.append(("paste", window, text)) or {"pasted": len(text)})
    monkeypatch.setattr(sessions, "background_copy", lambda session, window: {"text": "from the program"})
    monkeypatch.setattr(sessions, "background_wait", lambda session: calls.append(("wait", session)) or {})
    monkeypatch.setattr(sessions, "background_windows", lambda session: windows)
    monkeypatch.setattr(sessions, "background_capture",
                        lambda session, window=None, file_path=None, include_image=False: {
                            "window": 77, "blank": True, "png_base64": _png(True)})
    monkeypatch.setattr(sessions, "background_controls", lambda session, window=None: [
        {"depth": 0, "role": "window", "name": "Target", "value": None, "center": [30, 20]},
        {"depth": 1, "role": "edit", "name": "", "value": "typed", "center": [10, 10]}])
    monkeypatch.setattr(sessions, "background_state", lambda session, probe=None: {
        "schema": probe or "editor", "version": 2, "revision": None if probe else 5, "program": 5,
        "fields": {"screen": "map", "saved": True}})
    monkeypatch.setattr(sessions, "background_click",
                        lambda session, window, x, y: calls.append(("click", window, x, y)) or {})
    monkeypatch.setattr(sessions, "close_background_desktop",
                        lambda session: calls.append(("close", session)) or {"closed": True})
    return calls


def _act(tab, key):
    return dict(tab.menu_actions())[key]


def test_the_tab_opens_launches_shows_a_blank_window_by_its_controls_and_clicks(qapp, fake_sessions):
    from je_auto_control.gui.background_desktop_tab import BackgroundDesktopTab, split_command_line
    assert split_command_line('"C:\\Program Files\\App\\app.exe" --x C:\\data') == [
        "C:\\Program Files\\App\\app.exe", "--x", "C:\\data"]
    tab = BackgroundDesktopTab()
    try:
        tab._mode.setCurrentIndex(tab._mode.findData("offscreen"))
        tab._wake.setChecked(True)
        _act(tab, "bgd_open_btn")()
        assert _pump(qapp, lambda: tab._session == "s1")
        assert fake_sessions[0] == ("open", "offscreen", True)
        tab._command.setText("notepad.exe notes.txt")
        tab._chromium.setChecked(True)
        tab._unmodified.setChecked(True)
        _act(tab, "bgd_launch_btn")()
        assert _pump(qapp, lambda: tab._table.rowCount() == 1)
        assert fake_sessions[1:3] == [("launch", ["notepad.exe", "notes.txt"], True, False, True), ("wait", "s1")]
        _act(tab, "bgd_capture_btn")()
        assert _pump(qapp, lambda: tab._controls.count() == 2)               # blank picture -> controls read
        assert "typed" in tab._controls.item(1).text()
        _pump(qapp, lambda: not tab._op.busy)
        tab._controls.setCurrentRow(1)
        tab._text.setText("new text")
        _act(tab, "bgd_set_text_btn")()
        assert _pump(qapp, lambda: ("set_text", 10, 10, "new text") in fake_sessions)
        _pump(qapp, lambda: not tab._op.busy)
        _act(tab, "bgd_paste_btn")()
        assert _pump(qapp, lambda: ("paste", 77, "new text") in fake_sessions)
        _pump(qapp, lambda: not tab._op.busy)
        _act(tab, "bgd_copy_btn")()
        assert _pump(qapp, lambda: tab._text.text() == "from the program")
        assert "16" in tab._status.text()
        _pump(qapp, lambda: not tab._op.busy)
        tab._picture.clicked_at.emit(12, 8)
        assert _pump(qapp, lambda: ("click", 77, 12, 8) in fake_sessions)
        _pump(qapp, lambda: not tab._op.busy)
        _act(tab, "bgd_state_btn")()
        assert _pump(qapp, lambda: tab._controls.count() == 2 and tab._controls.item(0).text() == "screen = 'map'")
        assert "editor" in tab._status.text() and "5" in tab._status.text()
        _pump(qapp, lambda: not tab._op.busy)
        tab._probe.setText(" silent ")
        _act(tab, "bgd_state_btn")()
        assert _pump(qapp, lambda: "silent" in tab._status.text())           # read by probe: no revision to show
        assert "None" not in tab._status.text()
        _pump(qapp, lambda: not tab._op.busy)
        _act(tab, "bgd_close_btn")()
        assert _pump(qapp, lambda: ("close", "s1") in fake_sessions and tab._table.rowCount() == 0)
        assert tab._session is None
    finally:
        tab.dispose()
        tab.deleteLater()


def test_a_command_is_written_from_the_tab_and_shown_with_its_revision(qapp, fake_sessions, monkeypatch):
    from je_auto_control.gui.background_desktop_tab import BackgroundDesktopTab
    monkeypatch.setattr(sessions, "background_control", lambda session, fields: fake_sessions.append(
        ("control", session, fields)) or {"program": 5, "schema": "control", "version": 1, "revision": 31,
                                          "fields": fields})
    tab = BackgroundDesktopTab()
    try:
        _act(tab, "bgd_open_btn")()
        assert _pump(qapp, lambda: tab._session == "s1" and not tab._op.busy)
        tab._fields.setText('{"speed": ')
        _act(tab, "bgd_control_btn")()
        assert "JSON" in tab._status.text() and not [call for call in fake_sessions if call[0] == "control"]
        tab._fields.setText('{"speed": 5, "paused": true}')
        _act(tab, "bgd_control_btn")()
        assert _pump(qapp, lambda: "31" in tab._status.text())
        assert fake_sessions[-1] == ("control", "s1", {"speed": 5, "paused": True})
    finally:
        tab.dispose()
        tab.deleteLater()


def test_a_regression_spec_is_run_off_the_gui_thread_and_its_verdict_and_last_picture_shown(qapp, tmp_path,
                                                                                            monkeypatch):
    from je_auto_control.gui import background_desktop_tab
    Image.new("RGB", (60, 40), (0, 0, 0)).save(tmp_path / "final.png")
    asked = []
    monkeypatch.setattr(background_desktop_tab, "run_background_regression", lambda spec: asked.append(spec) or {
        "name": "editor typing", "passed": False, "folder": str(tmp_path),
        "checks": [{"name": "drive", "passed": True}, {"name": "baseline:final.png", "passed": False}]})
    tab = background_desktop_tab.BackgroundDesktopTab()
    try:
        monkeypatch.setattr(tab, "_pick_spec", lambda: str(tmp_path / "spec.json"))
        _act(tab, "bgd_regression_btn")()
        assert _pump(qapp, lambda: "1 of 2" in tab._status.text())
        assert asked == [str(tmp_path / "spec.json")]
        assert "editor typing" in tab._status.text()
        assert str(tmp_path) in tab._status.text()
        assert tab._picture.pixmap() is not None
        assert not tab._picture.pixmap().isNull()
        monkeypatch.setattr(tab, "_pick_spec", lambda: "")
        _pump(qapp, lambda: not tab._op.busy)
        _act(tab, "bgd_regression_btn")()                                   # the dialog cancelled: nothing runs
        assert len(asked) == 1
    finally:
        tab.dispose()
        tab.deleteLater()
