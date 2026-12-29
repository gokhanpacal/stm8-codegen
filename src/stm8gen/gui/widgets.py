"""Small widgets shared by the panels."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QRegularExpression, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from . import theme
from .i18n import tr


class Switch(QCheckBox):
    """A check box drawn as a sliding switch."""

    def sizeHint(self) -> QSize:
        return QSize(38, 22)

    minimumSizeHint = sizeHint

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:
        colors = theme.current
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(1, (self.height() - 20) / 2, 36, 20)
        on = self.isChecked()
        painter.setPen(QPen(QColor(colors.text), 1.5) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors.accent if on else colors.muted))
        painter.drawRoundedRect(track, 10, 10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QRectF(track.left() + (19 if on else 3), track.top() + 3, 14, 14))


class Section(QFrame):
    """One peripheral: a header that is always visible and settings that open below it."""

    opened = Signal()

    def __init__(self, title: str, switch: bool = True):
        super().__init__()
        self.setObjectName("section")
        self.switch = Switch() if switch else None
        self.hint = QLabel()
        self.hint.setObjectName("muted")
        self.arrow = QToolButton()
        self.arrow.setAccessibleName(f"{title}: {tr('Show or hide the settings')}")
        self.arrow.setIconSize(QSize(12, 12))
        self.arrow.setStyleSheet("padding: 3px;")
        self.arrow.clicked.connect(self._toggle)
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(9)
        if self.switch:
            self.switch.setAccessibleName(title)
            self.switch.clicked.connect(lambda on: self.set_open(True) if on else None)
            header.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(label)
        header.addStretch()
        header.addWidget(self.hint)
        header.addWidget(self.arrow)
        self.header = QWidget()
        self.header.setLayout(header)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.body = QWidget()
        self.content = QVBoxLayout(self.body)
        self.content.setContentsMargins(0, 8, 0, 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 7, 7, 7)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(self.body)
        self.set_open(False)

    def set_open(self, on: bool) -> None:
        self.body.setVisible(on)
        self.arrow.setIcon(QIcon(str(theme.ICONS / ("down.svg" if on else "right.svg"))))
        if on:
            self.opened.emit()

    def is_open(self) -> bool:
        return not self.body.isHidden()

    def _toggle(self) -> None:
        self.set_open(not self.is_open())

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.header.geometry().contains(event.position().toPoint()):
            self._toggle()

    def set_active(self, on: bool) -> None:
        if self.property("on") != on:
            self.setProperty("on", on)
            self.style().unpolish(self)
            self.style().polish(self)


class CHighlighter(QSyntaxHighlighter):
    KEYWORDS = (
        "break case char const continue default do else enum extern for goto if int long return short signed "
        "sizeof static struct switch typedef unsigned void volatile while uint8_t uint16_t uint32_t"
    )

    def __init__(self, document):
        super().__init__(document)
        self.set_colors()

    def set_colors(self) -> None:
        def style(color: str) -> QTextCharFormat:
            result = QTextCharFormat()
            result.setForeground(QColor(color))
            return result

        colors = theme.current
        self.rules = [
            (QRegularExpression(rf"\b({self.KEYWORDS.replace(' ', '|')})\b"), style(colors.keyword)),
            (QRegularExpression(r"\b(0[xX][0-9A-Fa-f]+|\d+)[uUlL]*\b"), style(colors.number)),
            (QRegularExpression(r"^\s*#\s*\w+"), style(colors.directive)),
            (QRegularExpression(r'"[^"]*"'), style(colors.number)),
        ]
        self.comment = style(colors.comment)
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        for pattern, style in self.rules:
            matches = pattern.globalMatch(text)
            while matches.hasNext():
                match = matches.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), style)
        start = 0 if self.previousBlockState() == 1 else text.find("/*")
        self.setCurrentBlockState(0)
        while start >= 0:
            end = text.find("*/", start)
            if end < 0:
                self.setCurrentBlockState(1)
                self.setFormat(start, len(text) - start, self.comment)
                return
            self.setFormat(start, end + 2 - start, self.comment)
            start = text.find("/*", end + 2)
