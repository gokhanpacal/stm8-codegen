"""Clickable drawing of a two-sided package."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core.chip import Chip
from . import theme
from .i18n import tr

@dataclass(frozen=True)
class PinState:
    kind: str  # a key of Theme.pins
    text: str = ""


class ChipView(QWidget):
    pin_selected = Signal(str)

    PIN_W, PIN_H, GAP, BODY_W = 60, 25, 9, 190

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr("Chip pins"))
        self.setMouseTracking(True)
        self._hovered: str | None = None
        self._chip: Chip | None = None
        self._states: dict[str, PinState] = {}
        self.selected: str | None = None

    def set_chip(self, chip: Chip, states: dict[str, PinState]) -> None:
        self._chip, self._states = chip, states
        self.updateGeometry()
        self.update()

    def select(self, name: str) -> None:
        self.selected = name
        self.update()
        self.pin_selected.emit(name)

    def _rows(self) -> int:
        return len(self._chip.pins) // 2 if self._chip else 10

    def sizeHint(self) -> QSize:
        return QSize(600, self._rows() * (self.PIN_H + self.GAP) + 40)

    def minimumSizeHint(self) -> QSize:
        return QSize(460, self.sizeHint().height())

    def _body(self) -> QRectF:
        height = self._rows() * (self.PIN_H + self.GAP) + self.GAP
        return QRectF((self.width() - self.BODY_W) / 2, (self.height() - height) / 2, self.BODY_W, height)

    def pin_rect(self, name: str) -> QRectF:
        number = self._chip.pins[name].number
        rows = self._rows()
        body = self._body()
        left = number <= rows
        row = number - 1 if left else 2 * rows - number
        x = body.left() - self.PIN_W if left else body.right()
        return QRectF(x, body.top() + self.GAP + row * (self.PIN_H + self.GAP), self.PIN_W, self.PIN_H)

    def _pin_at(self, point) -> str | None:
        if not self._chip:
            return None
        body = self._body()
        for name in self._chip.pins:
            rect = self.pin_rect(name)
            # the label beside the pin is clickable too
            if rect.left() < body.left():
                rect.setLeft(0)
            else:
                rect.setRight(self.width())
            if rect.contains(point):
                return name
        return None

    def _hover(self, name: str | None) -> None:
        if name != self._hovered:
            self._hovered = name
            self.setCursor(Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseMoveEvent(self, event) -> None:
        self._hover(self._pin_at(event.position()))

    def leaveEvent(self, event) -> None:
        self._hover(None)

    def mousePressEvent(self, event) -> None:
        name = self._pin_at(event.position())
        if name and event.button() == Qt.MouseButton.LeftButton:
            self.select(name)

    def keyPressEvent(self, event) -> None:
        step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(event.key())
        if step is None or not self._chip:
            super().keyPressEvent(event)
            return
        names = sorted(self._chip.pins, key=lambda n: self._chip.pins[n].number)
        index = names.index(self.selected) + step if self.selected in names else 0
        self.select(names[index % len(names)])

    def paintEvent(self, event) -> None:
        if not self._chip:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = theme.current
        body = self._body()
        painter.setPen(QPen(QColor(colors.chip_edge), 1.5))
        painter.setBrush(QColor(colors.chip))
        painter.drawRoundedRect(body, 12, 12)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors.chip_edge))
        painter.drawEllipse(QRectF(body.left() + 34, body.top() + 16, 11, 11))
        normal, bold = painter.font(), painter.font()
        bold.setBold(True)
        middle = body.center().y()
        painter.setFont(bold)
        painter.setPen(QColor("#ffffff"))
        name_rect = QRectF(body.left(), middle - 22, body.width(), 22)
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignCenter, self._chip.name)
        painter.setFont(normal)
        painter.setPen(QColor("#a9b4c6"))
        painter.drawText(name_rect.translated(0, 21), Qt.AlignmentFlag.AlignCenter, self._chip.package)

        for name, pin in self._chip.pins.items():
            rect = self.pin_rect(name)
            state = self._states.get(name, PinState("unused"))
            if name == self.selected:
                painter.setPen(QPen(QColor(colors.text), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(-2.5, -2.5, 2.5, 2.5), 8, 8)
            painter.setPen(Qt.PenStyle.NoPen)
            fill = QColor(colors.pins[state.kind])
            painter.setBrush(fill.lighter(118) if name == self._hovered else fill)
            painter.drawRoundedRect(rect, 6, 6)
            painter.setPen(QColor("#ffffff"))
            painter.setFont(bold)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, name)
            painter.setFont(normal)

            left = rect.left() < body.left()
            inside = QRectF(rect.right() + 8 if left else rect.left() - 30, rect.top(), 22, rect.height())
            painter.setPen(QColor("#a9b4c6"))
            side = Qt.AlignmentFlag.AlignLeft if left else Qt.AlignmentFlag.AlignRight
            painter.drawText(inside, side | Qt.AlignmentFlag.AlignVCenter, str(pin.number))

            width = max(0.0, body.left() - self.PIN_W - 16)
            label = QRectF(4 if left else rect.right() + 12, rect.top(), width, rect.height())
            side = Qt.AlignmentFlag.AlignRight if left else Qt.AlignmentFlag.AlignLeft
            painter.setPen(QColor(colors.text))
            text = painter.fontMetrics().elidedText(state.text, Qt.TextElideMode.ElideRight, int(width))
            painter.drawText(label, side | Qt.AlignmentFlag.AlignVCenter, text)
