"""Light and dark look: colors, style sheet and icons."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICONS = Path(__file__).parent / "icons"


@dataclass(frozen=True)
class Theme:
    window: str
    surface: str
    field: str
    hover: str
    border: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    danger: str
    # chip drawing
    chip: str
    chip_edge: str
    pins: dict[str, str]
    # C code
    comment: str
    keyword: str
    number: str
    directive: str


LIGHT = Theme(
    window="#f2f4f8", surface="#ffffff", field="#ffffff", hover="#e8edf6", border="#d5dce8",
    text="#1a2130", muted="#5a667a", accent="#2563eb", accent_hover="#1d4fc4", danger="#c62828",
    chip="#2a303b", chip_edge="#414a59",
    pins={"unused": "#64748b", "input": "#2563eb", "output": "#15803d",
          "peripheral": "#7c3aed", "power": "#454f5f", "conflict": "#dc2626"},
    comment="#5f7a61", keyword="#7c3aed", number="#b45309", directive="#2563eb",
)  # fmt: skip
DARK = Theme(
    window="#0e1117", surface="#161b24", field="#1d2430", hover="#252e3d", border="#2b3444",
    text="#e6ebf4", muted="#94a1b6", accent="#2f6fed", accent_hover="#4a84f5", danger="#ff7b7b",
    chip="#202734", chip_edge="#3a465a",
    pins={"unused": "#465268", "input": "#2f6fed", "output": "#16823f",
          "peripheral": "#8450e6", "power": "#2c3545", "conflict": "#dc2f2f"},
    comment="#7f9f86", keyword="#b79bff", number="#f0a35e", directive="#7fb0ff",
)  # fmt: skip

CHOICES = ("system", "light", "dark")
current = LIGHT


def resolve(choice: str) -> Theme:
    if choice == "system":
        dark = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        return DARK if dark else LIGHT
    return DARK if choice == "dark" else LIGHT


def apply(app, choice: str) -> None:
    global current
    current = t = resolve(choice)
    if app.style().name() != "fusion":  # native styles ignore parts of the style sheet
        app.setStyle("Fusion")
    palette, role = QPalette(), QPalette.ColorRole
    for roles, color in (
        ((role.Window, role.Button), t.window),
        ((role.Base, role.AlternateBase, role.ToolTipBase), t.surface),
        ((role.WindowText, role.Text, role.ButtonText, role.ToolTipText), t.text),
        ((role.Highlight,), t.accent),
        ((role.HighlightedText,), "#ffffff"),
        ((role.PlaceholderText,), t.muted),
    ):
        for item in roles:
            palette.setColor(item, QColor(color))
    for item in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, item, QColor(t.muted))
    sheet = _style_sheet(t)
    if app.styleSheet() != sheet:  # slow: it goes through every widget
        app.setPalette(palette)
        app.setStyleSheet(sheet)


def icon(name: str, color: str | None = None) -> QIcon:
    svg = (ICONS / f"{name}.svg").read_text(encoding="ascii")
    result = QIcon()
    for mode, stroke in ((QIcon.Mode.Normal, color or current.text), (QIcon.Mode.Disabled, current.muted)):
        renderer = QSvgRenderer(QByteArray(svg.replace("currentColor", stroke).encode()))
        for size in (20, 40):
            pixmap = QPixmap(QSize(size, size))
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
            result.addPixmap(pixmap, mode)
    return result


def _style_sheet(t: Theme) -> str:
    icons = ICONS.as_posix()
    return f"""
QToolTip {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border}; padding: 4px; }}
QMainWindow, QMenuBar, QToolBar, QStatusBar {{ background: {t.window}; }}
QMenuBar {{ padding: 2px 6px; }}
QMenuBar::item {{ padding: 4px 9px; border-radius: 5px; background: transparent; }}
QMenuBar::item:selected {{ background: {t.hover}; }}
QMenu {{ background: {t.surface}; border: 1px solid {t.border}; padding: 5px; }}
QMenu::item {{ padding: 6px 26px 6px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: {t.accent}; color: #ffffff; }}
QMenu::item:disabled {{ color: {t.muted}; background: transparent; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 5px 8px; }}
QToolBar {{ border: none; spacing: 4px; padding: 4px 10px 6px 10px; }}
QToolBar::separator {{ width: 1px; background: {t.border}; margin: 5px 6px; }}
QToolButton {{ padding: 6px 10px; border-radius: 7px; border: 1px solid transparent; }}
QToolButton:hover {{ background: {t.hover}; }}
QToolButton:focus {{ border-color: {t.accent}; }}
QToolButton:disabled {{ color: {t.muted}; }}
QToolButton#primary {{ background: {t.accent}; color: #ffffff; font-weight: 600; padding: 6px 14px; }}
QToolButton#primary:hover {{ background: {t.accent_hover}; }}
QToolButton#primary:disabled {{ background: {t.hover}; color: {t.muted}; }}
QStatusBar {{ color: {t.muted}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {t.muted}; padding: 0 8px; }}

QFrame#card, QTabWidget::pane {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 10px; }}
QTabWidget::pane {{ top: 4px; margin-bottom: 4px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {t.muted}; padding: 7px 14px; margin-right: 3px;
    border-radius: 7px; }}
QTabBar::tab:hover {{ background: {t.hover}; }}
QTabBar::tab:selected {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border}; font-weight: 600; }}
QTabBar::tab:focus {{ border: 1px solid {t.accent}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QSplitter::handle {{ background: transparent; }}

QLabel#title {{ font-size: 15pt; font-weight: 700; }}
QLabel#muted {{ color: {t.muted}; }}
QFrame#section {{ background: {t.window}; border: 1px solid {t.border}; border-radius: 9px; }}
QFrame#section[on="true"] {{ border-color: {t.accent}; }}
QLabel#sectionTitle {{ font-weight: 600; }}

QComboBox, QLineEdit, QAbstractSpinBox {{ background: {t.field}; color: {t.text}; border: 1px solid {t.border};
    border-radius: 6px; padding: 5px 8px; min-height: 18px;
    selection-background-color: {t.accent}; selection-color: #ffffff; }}
QComboBox:hover, QLineEdit:hover, QAbstractSpinBox:hover {{ border-color: {t.muted}; }}
QComboBox:focus, QLineEdit:focus, QAbstractSpinBox:focus {{ border-color: {t.accent}; }}
QComboBox:disabled, QLineEdit:disabled, QAbstractSpinBox:disabled {{ color: {t.muted}; background: transparent; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{icons}/down.svg"); width: 14px; height: 14px; }}
QComboBox QLineEdit {{ border: none; padding: 0; background: transparent; }}
QComboBox QAbstractItemView {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border};
    selection-background-color: {t.accent}; selection-color: #ffffff; outline: none; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ border: none; width: 20px; background: transparent; }}
QAbstractSpinBox::up-arrow {{ image: url("{icons}/up.svg"); width: 11px; height: 11px; }}
QAbstractSpinBox::down-arrow {{ image: url("{icons}/down.svg"); width: 11px; height: 11px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {t.muted}; border-radius: 4px;
    background: {t.field}; }}
QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; image: url("{icons}/check.svg"); }}
QCheckBox::indicator:focus {{ border-color: {t.accent}; }}
QPushButton {{ background: {t.field}; color: {t.text}; border: 1px solid {t.border}; border-radius: 6px;
    padding: 6px 14px; }}
QPushButton:hover {{ background: {t.hover}; }}
QPushButton:focus {{ border-color: {t.accent}; }}

QPlainTextEdit, QListWidget {{ background: transparent; color: {t.text}; border: none; padding: 6px;
    selection-background-color: {t.accent}; selection-color: #ffffff; outline: none; }}
QListWidget::item {{ padding: 5px; border-radius: 5px; }}
QListWidget::item:hover {{ background: {t.hover}; }}
QListWidget::item:selected {{ background: {t.hover}; }}
QScrollBar {{ background: transparent; border: none; }}
QScrollBar:vertical {{ width: 11px; }}
QScrollBar:horizontal {{ height: 11px; }}
QScrollBar::handle {{ background: {t.border}; border-radius: 4px; margin: 2px; min-width: 30px; min-height: 30px; }}
QScrollBar::handle:hover {{ background: {t.muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""
