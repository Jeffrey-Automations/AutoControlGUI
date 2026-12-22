"""Each page's fields: browse icons inside them, numbers at a number's width, result areas that explain themselves."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    widgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.fixture
def page(qapp):
    from PySide6.QtGui import QIntValidator
    from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QTextEdit, QVBoxLayout, QWidget

    class _Page(QWidget):
        FIELD_COMMANDS = {"browse": "path"}

        def __init__(self):
            super().__init__()
            self.path, self.count, self.other = QLineEdit(), QSpinBox(), QLineEdit()
            self.other.setValidator(QIntValidator())
            self.name, self.result, self.editor = QLineEdit(), QTextEdit(), QTextEdit()
            self.result.setReadOnly(True)
            self.editor.setPlaceholderText('[["AC_screen_size"]]')
            layout, form, alone, shared = QVBoxLayout(self), QFormLayout(), QHBoxLayout(), QHBoxLayout()
            form.addRow("Path", self.path)
            form.addRow("Count", self.count)
            alone.addWidget(QLabel("Port"))
            alone.addWidget(self.other)
            self.beside = QSpinBox()
            shared.addWidget(self.beside)
            shared.addWidget(self.name)
            for part in (form, alone, shared):
                layout.addLayout(part)
            layout.addWidget(self.result)
            layout.addWidget(self.editor)

    widget = _Page()
    yield widget
    widget.deleteLater()


def test_a_browse_command_becomes_an_icon_in_the_field_it_fills(page):
    from PySide6.QtWidgets import QToolButton

    from je_auto_control.gui.adaptive.command_bar import inline_commands
    from je_auto_control.gui.adaptive.page_fields import add_field_commands
    ran = []
    actions = [("browse", lambda: ran.append("browse")), ("start_record", lambda: ran.append("start"))]
    assert add_field_commands(page, actions) == 1
    assert add_field_commands(page, actions) == 0, "a page dressed twice keeps one icon"
    assert set(inline_commands(page)) == {"browse"}
    icon = page.path.findChild(QToolButton)
    assert icon.toolTip()
    icon.click()
    assert ran == ["browse"]


def test_a_number_does_not_take_the_width_of_a_line(page, qapp):
    from je_auto_control.gui.adaptive.page_fields import NUMBER_WIDTH, dress_fields
    dress_fields(page)
    dress_fields(page)
    page.resize(1100, 700)
    page.show()
    qapp.processEvents()
    for field in (page.count, page.other, page.beside):
        assert field.width() <= max(NUMBER_WIDTH, field.sizeHint().width())
    label_end = page.count.mapTo(page, page.count.rect().topLeft()).x()
    assert label_end == page.path.mapTo(page, page.path.rect().topLeft()).x(), "it starts where the other fields do"
    assert page.other.geometry().left() < 200, "it stays beside its label"
    assert page.name.width() > 800, "the text field beside a number takes the rest"
    page.close()


def test_a_result_area_says_what_will_appear_and_code_is_set_in_a_fixed_width_face(page):
    from je_auto_control.gui.adaptive.page_fields import dress_fields, retranslate_fields
    from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
    dress_fields(page)
    assert page.result.property("role") == page.editor.property("role") == "code"
    english, before = page.result.placeholderText(), language_wrapper.language
    assert english
    try:
        language_wrapper.reset_language("Traditional_Chinese")
        retranslate_fields(page)
        assert page.result.placeholderText() not in ("", english)
        assert page.editor.placeholderText() == '[["AC_screen_size"]]'
    finally:
        language_wrapper.reset_language(before)


def test_a_number_in_a_wrapping_row_keeps_its_place_beside_the_next_one(qapp):
    from PySide6.QtWidgets import QLabel, QSpinBox, QWidget

    from je_auto_control.gui.adaptive.flow_layout import field_pair, flow_of
    from je_auto_control.gui.adaptive.page_fields import dress_fields
    page, first, second = QWidget(), QSpinBox(), QSpinBox()
    page.setLayout(flow_of(field_pair(QLabel("Duration"), first), field_pair(QLabel("Threshold"), second)))
    dress_fields(page)
    page.resize(1000, 60)
    page.show()
    qapp.processEvents()
    gap = second.mapTo(page, second.rect().topLeft()).x() - first.mapTo(page, first.rect().topRight()).x()
    assert 0 < gap < 160
    page.deleteLater()


def test_a_field_that_starts_with_a_number_is_a_number_field_and_an_address_is_not(qapp):
    """Most pages set no validator: the scheduler's seconds were as wide as the page."""
    from PySide6.QtWidgets import QFormLayout, QLineEdit, QWidget

    from je_auto_control.gui.adaptive.page_fields import NUMBER_WIDTH, dress_fields
    page = QWidget()
    fields = {text: QLineEdit(text) for text in ("60", "0.8", "-3", "127.0.0.1", "", "8 rows")}
    form = QFormLayout(page)
    for text, field in fields.items():
        form.addRow(text or "empty", field)
    dress_fields(page)
    page.resize(900, 400)
    page.show()
    qapp.processEvents()
    narrow = {text for text, field in fields.items()
              if field.width() <= max(NUMBER_WIDTH, field.sizeHint().width())}
    assert narrow == {"60", "0.8", "-3"}
    page.deleteLater()


def test_a_column_is_at_least_as_wide_as_its_heading(qapp):
    from PySide6.QtWidgets import QTableWidget, QVBoxLayout, QWidget

    from je_auto_control.gui.adaptive.page_fields import dress_fields
    page, table = QWidget(), QTableWidget(0, 3)
    table.setHorizontalHeaderLabels(["ID", "The identifier of the managed task", "Error"])
    QVBoxLayout(page).addWidget(table)
    dress_fields(page)
    header = table.horizontalHeader()
    assert header.sectionSize(1) >= header.sectionSizeHint(1) > header.defaultSectionSize()
    page.deleteLater()


def test_an_ampersand_is_shown_and_a_title_carries_no_colon(qapp):
    from PySide6.QtWidgets import QGroupBox, QLabel, QPushButton, QWidget

    from je_auto_control.gui._i18n_helpers import TranslatableMixin
    from je_auto_control.gui.adaptive.command_bar import CommandBar
    from je_auto_control.gui.adaptive.surfaces import set_role

    class _Page(TranslatableMixin, QWidget):
        def __init__(self):
            super().__init__()
            self._tr_init()
            self.button = self._tr(QPushButton(), "locate_click")
            self.box = self._tr(QGroupBox(), "write_label")
            self.title = self._tr(set_role(QLabel(), "sectionTitle"), "detection_result")
            self.label = self._tr(QLabel(), "detection_result")

    page, bar = _Page(), CommandBar()
    for _ in range(2):
        assert page.button.text() == "Locate && Click", "one & would underline the next letter instead"
        assert not page.box.title().endswith(":")
        assert not page.title.text().endswith(":")
        assert page.label.text().endswith(":")
        page.retranslate()
    bar.set_commands([("locate_click", lambda: None)])
    assert bar.buttons[0].text() == "Locate && Click"
    assert "Locate & Click" in bar.buttons[0].toolTip()
    page.deleteLater()
    bar.deleteLater()


def test_the_flow_editor_follows_the_theme_and_marks_the_selected_node(qapp):
    from PySide6.QtGui import QPalette

    from je_auto_control.gui.flow_editor.scene import FlowGraphScene
    from je_auto_control.gui.script_builder.step_model import Step
    from je_auto_control.gui.theme import DARK, LIGHT, _palette
    before = QPalette(qapp.palette())
    scene = FlowGraphScene()
    try:
        scene.load([Step("AC_screen_size"), Step("AC_get_mouse_position")])
        for tokens in (DARK, LIGHT):
            qapp.setPalette(_palette(tokens))
            qapp.processEvents()
            assert scene.backgroundBrush().color().name() == tokens.window
            node = next(iter(scene._nodes.values()))
            assert node.brush().color().name() == tokens.surface_raised
        node.setSelected(True)
        assert node.brush().color().name() == LIGHT.accent
        node.setSelected(False)
        assert node.brush().color().name() == LIGHT.surface_raised
    finally:
        qapp.setPalette(before)
        scene.deleteLater()


def test_every_declared_field_command_exists_on_its_page(qapp):
    """A renamed field or command would silently leave its icon out."""
    from PySide6.QtWidgets import QLineEdit

    from je_auto_control.gui.adaptive.page_fields import add_field_commands
    from je_auto_control.gui.tab_registry import TAB_SPECS
    from importlib import import_module
    checked = 0
    for spec in TAB_SPECS:
        if not spec.module:
            continue
        kind = getattr(import_module(spec.module), spec.class_name)
        fields = getattr(kind, "FIELD_COMMANDS", None)
        if not fields:
            continue
        built = kind()
        try:
            assert all(isinstance(getattr(built, name), QLineEdit) for name in fields.values()), spec.key
            assert add_field_commands(built, built.menu_actions()) == len(fields), spec.key
            checked += 1
        finally:
            built.deleteLater()
    assert checked >= 14


@pytest.mark.parametrize("state, lit", [("stopped", False), ("idle", False), ("live", True), ("nonsense", False)])
def test_the_remote_desktop_lamp_is_filled_only_while_something_is_connected(qapp, state, lit):
    from je_auto_control.gui.remote_desktop._helpers import _StatusBadge
    lamp = _StatusBadge()
    lamp.set_state(state, "words")
    lamp.resize(200, 28)
    picture = lamp.grab().toImage()
    scale = picture.devicePixelRatio()
    middle = picture.pixelColor(int(8 * scale), int(14 * scale))
    background = picture.pixelColor(int(190 * scale), int(14 * scale))
    assert (middle != background) is lit
    assert lamp.text() == "words"
    lamp.deleteLater()
