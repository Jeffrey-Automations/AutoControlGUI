"""Design tokens and the stylesheet built from them.

One :class:`ThemeTokens` value holds every colour, radius and spacing the
window uses; :func:`build_stylesheet` turns it into Qt style sheet text and
:func:`apply_theme` puts it on a window together with a matching palette, so
the parts Qt draws itself (arrows, check marks, scroll handles) agree with it.
No image or font file ships with it: the one picture, the cross on a tab's close
button, is drawn in code (:mod:`je_auto_control.gui._tab_close_icon`).
"""
from dataclasses import dataclass
from typing import Any, Dict, Optional

FONT_FAMILY = ('"Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Helvetica Neue", '
               '"Noto Sans", "Microsoft JhengHei UI", "PingFang TC", "Noto Sans CJK TC", sans-serif')
#: Action lists, results and logs, where columns and brackets have to line up.
CODE_FAMILY = ('"Cascadia Mono", "Consolas", "SF Mono", "Menlo", "DejaVu Sans Mono", "Noto Sans Mono", '
               '"Microsoft JhengHei UI", "PingFang TC", "Noto Sans CJK TC", monospace')


@dataclass(frozen=True)
class ThemeTokens:
    """Colours and metrics for one theme."""

    name: str
    window: str
    surface: str
    surface_raised: str
    border: str
    text: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_text: str
    selection: str
    hover: str
    danger: str
    danger_text: str = "#ffffff"
    success: str = "#3fb950"
    warning: str = "#d29922"
    radius: int = 4
    radius_large: int = 6
    spacing: int = 8
    font_family: str = FONT_FAMILY
    code_family: str = CODE_FAMILY


# Graphite with a teal accent: red is kept for what is recording, running or
# wrong, so nothing else on screen may come near it.
DARK = ThemeTokens(
    name="dark", window="#15191a", surface="#1c2223", surface_raised="#263032", border="#354143",
    text="#e6ebea", text_muted="#98a6a5", accent="#4fc3b5", accent_hover="#74d4c8", accent_text="#06201c",
    selection="#1f4a46", hover="#2a3536", danger="#ff7b72", danger_text="#2b0b08",
    success="#8bcf7a", warning="#e6b450",
)
LIGHT = ThemeTokens(
    name="light", window="#eff2f1", surface="#ffffff", surface_raised="#e4e9e8", border="#c9d1d0",
    text="#182120", text_muted="#546361", accent="#0a766a", accent_hover="#085f55", accent_text="#ffffff",
    selection="#c9e9e4", hover="#e0e7e5", danger="#b3261e", danger_text="#ffffff",
    success="#2e7d32", warning="#8a5a00",
)
THEMES: Dict[str, ThemeTokens] = {DARK.name: DARK, LIGHT.name: LIGHT}
DEFAULT_THEME = DARK.name


def theme_named(name: str) -> ThemeTokens:
    """Return the theme called ``name``, or the default for an unknown name."""
    return THEMES.get(name, THEMES[DEFAULT_THEME])


def font_rule(point_size: int) -> str:
    """Style sheet rule setting the text size everywhere."""
    return f"* {{ font-size: {int(point_size)}pt; }}"


def type_scale_rules(point_size: int) -> str:
    """Rules sizing page titles, section titles and hints relative to the body text size.

    A ``QLabel[role=...]`` selector outranks the ``*`` of :func:`font_rule`, so
    these win whatever order the two are in.
    """
    size = int(point_size)
    return "\n".join((
        f'QLabel[role="pageTitle"] {{ font-size: {size + 6}pt; }}',
        f'QLabel[role="sectionTitle"], QGroupBox {{ font-size: {size + 1}pt; }}',
        f'QLabel[role="emptyMessage"] {{ font-size: {size + 2}pt; }}',
        f'QLabel[role="hint"], QLabel[role="pageSubtitle"] {{ font-size: {max(size - 1, 8)}pt; }}',
        f'#FeatureHomeBrand {{ font-size: {size + 6}pt; }}',
    ))


_TEMPLATE = """
QWidget {{ background-color: {window}; color: {text}; font-family: {font_family}; }}
QMainWindow, QDialog, QDockWidget {{ background-color: {window}; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QToolTip {{ background-color: {surface_raised}; color: {text}; border: 1px solid {border};
    padding: {half}px {spacing}px; border-radius: {radius}px; }}

QMenuBar {{ background-color: {window}; border-bottom: 1px solid {border}; padding: 2px {half}px; }}
QMenuBar::item {{ background: transparent; padding: {half}px {spacing}px; border-radius: {radius}px; }}
QMenuBar::item:selected, QMenuBar::item:pressed {{ background-color: {hover}; }}
QMenu {{ background-color: {surface}; border: 1px solid {border}; border-radius: {radius}px; padding: {half}px; }}
QMenu::item {{ padding: {half}px {wide}px {half}px {wide}px; border-radius: {small}px; }}
QMenu::item:selected {{ background-color: {selection}; }}
QMenu::item:disabled {{ color: {text_muted}; }}
QMenu::separator {{ height: 1px; background: {border}; margin: {half}px {spacing}px; }}

QTabWidget::pane {{ border: 1px solid {border}; border-radius: {radius}px; background-color: {surface}; top: -1px; }}
QTabWidget#WorkspaceTabs::pane {{ border: 0; border-top: 1px solid {border}; border-radius: 0;
    background-color: {window}; }}
QTabBar {{ background: transparent; qproperty-drawBase: 0; }}
QTabBar::tab {{ background: transparent; color: {text_muted}; padding: {spacing}px {wide}px;
    border: 1px solid transparent; border-top-left-radius: {radius}px; border-top-right-radius: {radius}px;
    margin-right: 2px; }}
QTabBar::tab:hover {{ color: {text}; background-color: {hover}; }}
QTabBar::tab:selected {{ color: {text}; background-color: {surface}; border-color: {border};
    border-bottom: 2px solid {accent}; }}

QPushButton, QToolButton {{ background-color: {surface_raised}; border: 1px solid {border};
    border-radius: {radius}px; padding: {half}px {wide}px; min-height: 20px; }}
QPushButton:hover, QToolButton:hover {{ background-color: {hover}; border-color: {accent}; }}
QPushButton:pressed, QToolButton:pressed {{ background-color: {selection}; }}
QPushButton:default {{ background-color: {accent}; color: {accent_text}; border-color: {accent}; }}
QPushButton:default:hover {{ background-color: {accent_hover}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {text_muted}; background-color: {window}; }}
QLineEdit QToolButton {{ padding: 0; min-height: 0; border: 0; background: transparent; }}
QLineEdit QToolButton:hover {{ background-color: {hover}; }}
QTabBar QToolButton {{ padding: 0; min-height: 0; border-radius: {small}px; }}

QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateTimeEdit, QTimeEdit {{
    background-color: {surface}; border: 1px solid {border}; border-radius: {radius}px;
    padding: {half}px {spacing}px; selection-background-color: {selection}; selection-color: {text}; }}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus {{ border-color: {accent}; }}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled {{ color: {text_muted}; }}
QComboBox QAbstractItemView {{ background-color: {surface}; border: 1px solid {border};
    selection-background-color: {selection}; selection-color: {text}; outline: 0; }}

QTreeView, QListView, QTableView {{ background-color: {surface}; alternate-background-color: {window};
    border: 1px solid {border}; border-radius: {radius}px; gridline-color: {border}; outline: 0; }}
QTreeView::item, QListView::item {{ padding: {small}px {half}px; border-radius: {small}px; }}
QTreeView::item:hover, QListView::item:hover, QTableView::item:hover {{ background-color: {hover}; }}
QTreeView::item:selected, QListView::item:selected, QTableView::item:selected {{
    background-color: {selection}; color: {text}; }}
QHeaderView::section {{ background-color: {surface_raised}; color: {text_muted}; border: 0;
    border-bottom: 1px solid {border}; padding: {half}px {spacing}px; }}
QTableCornerButton::section {{ background-color: {surface_raised}; border: 0; }}

QGroupBox {{ border: 1px solid {border}; border-radius: {radius_large}px; margin-top: 0;
    padding: 2.3em {spacing}px {spacing}px {spacing}px; background-color: {surface}; font-weight: 600; }}
QGroupBox[collapsed="true"] {{ padding-bottom: 0; }}
QGroupBox::title {{ subcontrol-origin: padding; subcontrol-position: top left; left: {wide}px; top: {spacing}px;
    padding: 0; color: {text}; background: transparent; }}
QGroupBox QLabel, QGroupBox QCheckBox, QGroupBox QRadioButton, QGroupBox QPushButton,
QGroupBox QLineEdit, QGroupBox QComboBox, QGroupBox QAbstractItemView {{ font-weight: normal; }}
QFrame[role="card"] {{ background-color: {surface}; border: 1px solid {border}; border-radius: {radius_large}px; }}
QFrame[role="card"] QAbstractItemView, QGroupBox QAbstractItemView, QFrame[role="card"] QTextEdit,
QGroupBox QTextEdit, QFrame[role="card"] QPlainTextEdit, QGroupBox QPlainTextEdit {{
    background-color: {window}; alternate-background-color: {surface}; border-color: transparent; }}
QFrame[role="card"] QTextEdit:focus, QGroupBox QTextEdit:focus, QFrame[role="card"] QPlainTextEdit:focus,
QGroupBox QPlainTextEdit:focus {{ border-color: {accent}; }}
QTextEdit[role="code"], QPlainTextEdit[role="code"] {{ font-family: {code_family}; }}
QWidget[role="bare"] {{ background: transparent; }}
QLabel[role="pageTitle"] {{ font-weight: 600; color: {text}; }}
QLabel[role="pageSubtitle"], QLabel[role="hint"] {{ color: {text_muted}; }}
QLabel[role="sectionTitle"] {{ font-weight: 600; color: {text}; }}
QLabel[role="emptyMessage"] {{ color: {text_muted}; }}
QLabel[role="danger"] {{ color: {danger}; }}
QFrame[role="banner"] {{ background-color: {surface}; border: 1px solid {border}; border-left: 4px solid {border};
    border-radius: {radius_large}px; }}
QFrame[role="banner"][kind="error"] {{ border-color: {danger}; }}
QFrame[role="banner"][kind="permission"] {{ border-color: {warning}; }}
QLabel[role="success"] {{ color: {success}; }}
QLabel[role="warning"] {{ color: {warning}; }}
QLabel[role="accent"] {{ color: {accent}; }}
QPushButton[role="primary"] {{ background-color: {accent}; color: {accent_text}; border-color: {accent}; }}
QPushButton[role="primary"]:hover {{ background-color: {accent_hover}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background-color: {border}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background-color: {text_muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSplitter::handle {{ background-color: {border}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QSplitter[role="cards"]::handle {{ background-color: transparent; border-radius: {small}px; }}
QSplitter[role="cards"]::handle:horizontal {{ width: 12px; }}
QSplitter[role="cards"]::handle:vertical {{ height: 12px; }}
QSplitter[role="cards"]::handle:hover {{ background-color: {hover}; }}
QProgressBar {{ background-color: {surface_raised}; border: 0; border-radius: {small}px; text-align: center; }}
QProgressBar::chunk {{ background-color: {accent}; border-radius: {small}px; }}
QStatusBar {{ background-color: {window}; border-top: 1px solid {border}; color: {text_muted}; }}

#CommandBar {{ background-color: {window}; border-bottom: 1px solid {border}; }}
#CommandBar QPushButton {{ background-color: transparent; border-color: transparent; padding: {half}px 12px; }}
#CommandBar QPushButton:hover {{ background-color: {hover}; }}
#CommandBar QPushButton:pressed {{ background-color: {selection}; }}
#CommandBar QPushButton:focus {{ border-color: {accent}; }}
#CommandBar QPushButton[role="primary"] {{ background-color: {accent}; border-color: {accent}; font-weight: 600; }}
#CommandBar QPushButton[role="primary"]:hover {{ background-color: {accent_hover}; }}
#CommandBar QPushButton[role="primary"]:focus {{ border-color: {text}; }}
#RunLight {{ background: transparent; color: {text_muted}; }}
#RunLight[lit="true"] {{ color: {danger}; }}
#RunStatus {{ background: transparent; }}
QPushButton#StopButton {{ background-color: {danger}; color: {danger_text}; border-color: {danger};
    font-weight: 600; padding: 2px 12px; }}
QPushButton#StopButton:hover, QPushButton#StopButton:focus {{ border-color: {text}; }}
QPushButton#StopButton:disabled {{ background-color: transparent; color: {text_muted}; border-color: {border};
    font-weight: 400; }}
QLabel#StatusLamp {{ color: {text_muted}; }}
QLabel#StatusLamp[state="running"], QLabel#StatusLamp[state="live"] {{ color: {success}; font-weight: 600; }}
QLabel#StatusLamp[state="starting"], QLabel#StatusLamp[state="connecting"] {{ color: {warning}; }}
QLabel#StatusLamp[state="error"] {{ color: {danger}; font-weight: 600; }}
#CommandPalette {{ background-color: {surface}; border: 1px solid {accent}; }}
#CommandPalette QListWidget {{ border: 0; }}
#CommandPalette QLineEdit {{ background-color: {window}; padding: {spacing}px; }}
QPushButton#HomeLink {{ background: transparent; border: 1px solid transparent; text-align: left;
    padding: {half}px {half}px; }}
QPushButton#HomeLink:hover {{ background-color: {hover}; }}
QPushButton#HomeLink:focus {{ border-color: {accent}; }}
#FeatureHome {{ background-color: {window}; }}
#FeatureHomeBrand {{ font-weight: 600; color: {text}; }}
#FeatureHomeSearch {{ background-color: {surface}; padding: {half}px {spacing}px; min-width: 200px; }}
#FeatureHomeEmpty {{ color: {text_muted}; padding: {wide}px; }}
#FeatureCard QPushButton#FeatureTile {{ background: transparent; border: 1px solid transparent; text-align: left;
    padding: {half}px {half}px; }}
#FeatureCard QPushButton#FeatureTile:hover {{ background-color: {hover}; }}
#FeatureCard QPushButton#FeatureTile:focus {{ border-color: {accent}; }}
#FeatureCard QPushButton#FeatureTile[open="true"] {{ color: {accent}; font-weight: 600; }}
QToolButton#WorkspaceCornerButton {{ background: transparent; border: 0; border-radius: {radius}px;
    padding: {half}px; margin: 0 {half}px; }}
QToolButton#WorkspaceCornerButton:hover {{ background-color: {hover}; }}
QToolButton#WorkspaceCornerButton:checked {{ background-color: {selection}; }}
#DetailsOverlay {{ background-color: {surface}; border: 1px solid {border}; }}
#ExecutionDetails {{ background-color: {surface}; border: 0; border-left: 1px solid {border}; }}
"""


def build_stylesheet(tokens: ThemeTokens) -> str:
    """Return the Qt style sheet for ``tokens``."""
    values = dict(vars(tokens))
    values.update(half=tokens.spacing // 2, wide=tokens.spacing * 2, small=max(tokens.radius - 2, 2))
    return _TEMPLATE.format(**values).strip()


def _palette(tokens: ThemeTokens) -> Any:
    from PySide6.QtGui import QColor, QPalette
    role = QPalette.ColorRole
    palette = QPalette()
    for target, colour in (
            (role.Window, tokens.window), (role.WindowText, tokens.text), (role.Base, tokens.surface),
            (role.AlternateBase, tokens.window), (role.Text, tokens.text), (role.Button, tokens.surface_raised),
            (role.ButtonText, tokens.text), (role.ToolTipBase, tokens.surface_raised),
            (role.ToolTipText, tokens.text), (role.Highlight, tokens.accent),
            (role.HighlightedText, tokens.accent_text), (role.PlaceholderText, tokens.text_muted),
            (role.Link, tokens.accent), (role.BrightText, tokens.danger)):
        palette.setColor(target, QColor(colour))
    for target in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, target, QColor(tokens.text_muted))
    return palette


def apply_theme(window: Any, tokens: ThemeTokens, point_size: Optional[int] = None) -> str:
    """Style ``window`` with ``tokens``; return the style sheet without the font rule.

    ``point_size`` appends :func:`font_rule`, so the size is set on top of the
    theme instead of replacing it.
    """
    from je_auto_control.gui._arrow_icons import arrow_rules
    from je_auto_control.gui._tab_close_icon import close_button_rules
    sheet = "\n".join(part for part in (build_stylesheet(tokens), close_button_rules(tokens), arrow_rules(tokens))
                      if part)
    palette = _palette(tokens)
    window.setPalette(palette)
    # A widget a style sheet styles starts from the *application* palette, not
    # its window's: on Windows that palette carries the system accent colour,
    # so check boxes were drawn in the user's accent instead of the theme's.
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if isinstance(app, QApplication) and window.isWindow():
        app.setPalette(palette)
    window.setStyleSheet(sheet if point_size is None
                         else f"{sheet}\n{font_rule(point_size)}\n{type_scale_rules(point_size)}")
    return sheet


def prepare_application(app: Any) -> None:
    """Give ``app`` the Fusion style, which follows the palette on every platform.

    Fusion's own check box and radio button outlines all but vanish on the dark
    theme, so those two are drawn by
    :class:`~je_auto_control.gui.adaptive.style.AdaptiveStyle` instead.
    """
    from je_auto_control.gui.adaptive.style import AdaptiveStyle
    app.setStyle(AdaptiveStyle("Fusion"))
