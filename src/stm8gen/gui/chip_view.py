"""Clickable drawing of a two-sided package."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QWidget

from ..core.chip import Chip

COLORS = {
    "unused": "#69707b",
    "input": "#1769c2",
    "output": "#2c7a3d",
    "peripheral": "#8a4fbf",
    "power": "#4b5058",
    "conflict": "#c62f2f",
}


@dataclass(frozen=True)
class PinState:
    kind: str  # a key of COLORS
    text: str = ""


class ChipView(QWidget):
    pin_selected = Signal(str)

    PIN_W, PIN_H, GAP = 58, 24, 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Chip pins")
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
        return QSize(560, self._rows() * (self.PIN_H + self.GAP) + 60)

    def minimumSizeHint(self) -> QSize:
        return QSize(460, self.sizeHint().height())

    def _body(self) -> QRectF:
        height = self._rows() * (self.PIN_H + self.GAP) + self.GAP
        return QRectF((self.width() - 170) / 2, (self.height() - height) / 2, 170, height)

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
        body = self._body()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2b2f36"))
        painter.drawRoundedRect(body, 6, 6)
        painter.setBrush(QColor("#8a919c"))
        painter.drawEllipse(QRectF(body.left() + 30, body.top() + 17, 9, 9))
        painter.setPen(QColor("#ffffff"))
        painter.drawText(body, Qt.AlignmentFlag.AlignCenter, f"{self._chip.name}\n{self._chip.package}")

        text_color = self.palette().color(QPalette.ColorRole.WindowText)
        for name, pin in self._chip.pins.items():
            rect = self.pin_rect(name)
            state = self._states.get(name, PinState("unused"))
            painter.setPen(QPen(text_color, 3) if name == self.selected else Qt.PenStyle.NoPen)
            painter.setBrush(QColor(COLORS[state.kind]))
            painter.drawRoundedRect(rect, 3, 3)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, name)

            left = rect.left() < body.left()
            inside = QRectF(rect.right() + 5 if left else rect.left() - 27, rect.top(), 22, rect.height())
            painter.setPen(QColor("#b9bfc9"))
            side = Qt.AlignmentFlag.AlignLeft if left else Qt.AlignmentFlag.AlignRight
            painter.drawText(inside, side | Qt.AlignmentFlag.AlignVCenter, str(pin.number))

            width = max(0.0, body.left() - self.PIN_W - 12)
            label = QRectF(4 if left else rect.right() + 8, rect.top(), width, rect.height())
            side = Qt.AlignmentFlag.AlignRight if left else Qt.AlignmentFlag.AlignLeft
            painter.setPen(text_color)
            text = painter.fontMetrics().elidedText(state.text, Qt.TextElideMode.ElideRight, int(width))
            painter.drawText(label, side | Qt.AlignmentFlag.AlignVCenter, text)
