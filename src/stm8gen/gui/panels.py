"""Settings panels. Each edits the Project in place and emits changed."""

from __future__ import annotations

from PySide6.QtCore import QRegularExpression, Qt, Signal
from PySide6.QtGui import QIntValidator, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core.chip import Chip
from ..core.clock import compute_clock
from ..core.peripherals import compute_adc_clock, compute_baud, compute_i2c, compute_pwm, compute_spi, compute_tick
from ..core.project import I2C_SPEEDS, PWM_CHANNELS, RX_BUFFERS, PinConfig, Project, PwmConfig, SpiConfig, Uart1Config

MODES = {
    None: "Not used",
    "input-floating": "Input, floating",
    "input-pullup": "Input, pull-up",
    "output-pp": "Output, push-pull",
    "output-od": "Output, open-drain",
}
INTERRUPTS = {None: "None", "falling": "Falling edge", "rising": "Rising edge", "both": "Both edges"}
SPI_SPEEDS = (8_000_000, 4_000_000, 2_000_000, 1_000_000, 500_000, 250_000, 125_000)
SOURCES = {
    "hsi": "Internal 16 MHz (HSI)",
    "hse-crystal": "External crystal (HSE)",
    "hse-external": "External clock signal (HSE)",
}


def format_hz(hz: int) -> str:
    for unit, size in (("MHz", 1_000_000), ("kHz", 1_000)):
        if hz >= size:
            return f"{hz / size:.6g} {unit}"
    return f"{hz} Hz"


def _fill(combo: QComboBox, items: dict) -> QComboBox:
    for data, text in items.items():
        combo.addItem(text, data)
    return combo


def _note() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class Panel(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._loading = False
        self.project: Project | None = None
        self.chip: Chip | None = None

    def load(self, project: Project, chip: Chip) -> None:
        """Show the project's values without reporting them as edits."""
        self.project, self.chip = project, chip
        self._loading = True
        try:
            self._show()
        finally:
            self._loading = False

    def _edited(self, *_) -> None:
        if not self._loading and self.project:
            self._store()
            self.load(self.project, self.chip)
            self.changed.emit()

    def _show(self) -> None:
        raise NotImplementedError

    def _store(self) -> None:
        raise NotImplementedError


class PinPanel(Panel):
    def __init__(self):
        super().__init__()
        self.pin: str | None = None
        self.reserved: dict[str, str] = {}
        self.title = QLabel()
        font = self.title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.2)
        self.title.setFont(font)
        self.info = _note()
        self.mode = _fill(QComboBox(), MODES)
        self.label = QLineEdit()
        self.label.setPlaceholderText("LED")
        self.label.setMaxLength(32)
        self.label.setValidator(QRegularExpressionValidator(QRegularExpression("[A-Za-z][A-Za-z0-9_]*")))
        self.initial = _fill(QComboBox(), {"low": "Low", "high": "High"})
        self.speed = _fill(QComboBox(), {"slow": "Slow, 2 MHz", "fast": "Fast, 10 MHz"})
        self.interrupt = _fill(QComboBox(), INTERRUPTS)
        self.interrupt.setToolTip("All pins of one port share the same edge setting")
        self.form = QFormLayout()
        self.form.addRow("Mode", self.mode)
        self.form.addRow("Label", self.label)
        self.form.addRow("Start level", self.initial)
        self.form.addRow("Speed", self.speed)
        self.form.addRow("Interrupt", self.interrupt)
        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.info)
        layout.addLayout(self.form)
        layout.addStretch()
        for combo in (self.mode, self.initial, self.speed, self.interrupt):
            combo.activated.connect(self._edited)
        self.label.editingFinished.connect(self._label_edited)

    def show_pin(self, name: str) -> None:
        self.pin = name
        self.load(self.project, self.chip)

    def _label_edited(self) -> None:
        cfg = self.project.pins.get(self.pin) if self.project else None
        if cfg and (self.label.text().upper() or None) != cfg.label:
            self._edited()

    def _show(self) -> None:
        pin = self.chip.pins.get(self.pin or "")
        if not pin:
            self.title.setText("No pin selected")
            self.info.setText("Click a pin on the chip.")
            for row in range(self.form.rowCount()):
                self.form.setRowVisible(row, False)
            return
        cfg = self.project.pins.get(pin.name)
        user = self.reserved.get(pin.name)
        self.title.setText(f"{pin.name}, pin {pin.number}")
        lines = []
        if user:
            lines.append(f"Used by {user}.")
            if cfg:
                lines.append("It is also set up as GPIO: set the mode to Not used, or turn the other use off.")
        elif pin.kind == "io" and not pin.push_pull:
            lines.append("True open-drain: needs an external pull-up to go high.")
        if pin.kind != "io":
            lines.append("Power supply pin." if pin.kind == "power" else "Reset pin.")
        if pin.functions:
            lines.append("Functions: " + ", ".join(pin.functions))
        self.info.setText("\n".join(lines))

        for index in range(self.mode.count()):
            mode = self.mode.itemData(index)
            possible = mode is None or not user
            if mode == "input-pullup":
                possible = possible and pin.pull_up
            elif mode == "output-pp":
                possible = possible and pin.push_pull
            self.mode.model().item(index).setEnabled(possible)
        output = bool(cfg and cfg.is_output)
        self.form.setRowVisible(self.mode, pin.kind == "io" and (not user or cfg is not None))
        self.form.setRowVisible(self.label, cfg is not None)
        self.form.setRowVisible(self.initial, output)
        self.form.setRowVisible(self.speed, output and pin.fast)
        self.form.setRowVisible(self.interrupt, cfg is not None and not output)
        self.mode.setCurrentIndex(self.mode.findData(cfg.mode if cfg else None))
        self.label.setText(cfg.label or "" if cfg else "")
        self.initial.setCurrentIndex(self.initial.findData(cfg.initial if cfg else "low"))
        self.speed.setCurrentIndex(self.speed.findData(cfg.speed if cfg else "slow"))
        self.interrupt.setCurrentIndex(self.interrupt.findData(cfg.interrupt if cfg else None))

    def _store(self) -> None:
        mode = self.mode.currentData()
        if mode is None:
            self.project.pins.pop(self.pin, None)
            return
        cfg = PinConfig(mode, self.label.text().upper() or None)
        if cfg.is_output:
            cfg.initial = self.initial.currentData()
            cfg.speed = self.speed.currentData() if self.chip.pins[self.pin].fast else "slow"
        else:
            cfg.interrupt = self.interrupt.currentData()
        self.project.pins[self.pin] = cfg


class ClockPanel(Panel):
    def __init__(self):
        super().__init__()
        self.source = _fill(QComboBox(), SOURCES)
        self.hse = QSpinBox()
        self.hse.setSuffix(" Hz")
        self.hse.setGroupSeparatorShown(True)
        self.hse.setKeyboardTracking(False)
        self.hsi_div = _fill(QComboBox(), {d: f"/ {d}" for d in (1, 2, 4, 8)})
        self.cpu_div = _fill(QComboBox(), {1 << n: f"/ {1 << n}" for n in range(8)})
        self.master, self.cpu = QLabel(), QLabel()
        self.form = QFormLayout(self)
        self.form.addRow("Source", self.source)
        self.form.addRow("HSE frequency", self.hse)
        self.form.addRow("HSI divider", self.hsi_div)
        self.form.addRow("Peripheral clock", self.master)
        self.form.addRow("CPU divider", self.cpu_div)
        self.form.addRow("CPU clock", self.cpu)
        for combo in (self.source, self.hsi_div, self.cpu_div):
            combo.activated.connect(self._edited)
        self.hse.valueChanged.connect(self._edited)

    def _show(self) -> None:
        clock = self.project.clock
        hsi = clock.source == "hsi"
        self.hse.setRange(1, self.chip.hse_max_hz)
        self.source.setCurrentIndex(self.source.findData(clock.source))
        self.hse.setValue(clock.hse_hz or 8_000_000)
        self.hsi_div.setCurrentIndex(self.hsi_div.findData(clock.hsi_div))
        self.cpu_div.setCurrentIndex(self.cpu_div.findData(clock.cpu_div))
        self.form.setRowVisible(self.hse, not hsi)
        self.form.setRowVisible(self.hsi_div, hsi)
        tree = compute_clock(self.chip, clock)
        self.master.setText(format_hz(tree.f_master))
        self.cpu.setText(format_hz(tree.f_cpu))

    def _store(self) -> None:
        clock = self.project.clock
        clock.source = self.source.currentData()
        hsi = clock.source == "hsi"
        clock.hse_hz = None if hsi else self.hse.value()
        clock.hsi_div = self.hsi_div.currentData() if hsi else 1
        clock.cpu_div = self.cpu_div.currentData()


class PeripheralPanel(Panel):
    def __init__(self):
        super().__init__()
        self.tick = QCheckBox("TIM4: 1 ms tick")
        self.tick_info = _note()
        self.pwm = QCheckBox("TIM2: PWM")
        self.frequency = QSpinBox()
        self.frequency.setRange(1, 1_000_000)
        self.frequency.setValue(1000)
        self.frequency.setSuffix(" Hz")
        self.frequency.setGroupSeparatorShown(True)
        self.frequency.setKeyboardTracking(False)
        self.channels: dict[str, tuple[QCheckBox, QDoubleSpinBox]] = {}
        self.pwm_form = QFormLayout()
        self.pwm_form.addRow("Frequency", self.frequency)
        for name in PWM_CHANNELS:
            enabled, duty = QCheckBox(name), QDoubleSpinBox()
            duty.setRange(0, 100)
            duty.setValue(50)
            duty.setSuffix(" % duty")
            duty.setKeyboardTracking(False)
            duty.setAccessibleName(f"{name} duty")
            self.channels[name] = enabled, duty
            self.pwm_form.addRow(enabled, duty)
            enabled.clicked.connect(self._edited)
            duty.valueChanged.connect(self._edited)
        self.pwm_info = _note()
        self.uart = QCheckBox("UART1")
        self.spi = QCheckBox("SPI master")
        self.spi_speed = _fill(QComboBox(), {hz: format_hz(hz) for hz in SPI_SPEEDS})
        self.spi_speed.setCurrentIndex(self.spi_speed.findData(1_000_000))
        self.spi_mode = _fill(QComboBox(), {
            0: "0: idle low, first edge", 1: "1: idle low, second edge",
            2: "2: idle high, first edge", 3: "3: idle high, second edge",
        })
        self.spi_info = _note()
        self.i2c = QCheckBox("I2C master")
        self.i2c_speed = _fill(QComboBox(), {hz: format_hz(hz) for hz in I2C_SPEEDS})
        self.i2c_info = _note()
        self.adc_title = QLabel("ADC1 inputs")
        self.adc_layout = QVBoxLayout()
        self.adc: dict[str, QCheckBox] = {}  # made for the chip in _show_adc
        self.adc_info = _note()
        self.baud = QComboBox()
        self.baud.setEditable(True)
        self.baud.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.baud.addItems([str(b) for b in (9600, 19200, 38400, 57600, 115200, 230400)])
        self.baud.setValidator(QIntValidator(1, 2_000_000))
        self.uart_info = _note()
        form = QFormLayout()
        form.addRow("Baud rate", self.baud)
        self.rx_buffer = _fill(QComboBox(), {n: f"{n} bytes" if n else "None" for n in RX_BUFFERS})
        self.rx_buffer.setCurrentIndex(self.rx_buffer.findData(Uart1Config.rx_buffer))
        self.rx_buffer.setToolTip("Keeps received bytes in RAM until your program reads them")
        form.addRow("Receive buffer", self.rx_buffer)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tick)
        layout.addWidget(self.tick_info)
        layout.addSpacing(12)
        layout.addWidget(self.pwm)
        layout.addLayout(self.pwm_form)
        layout.addWidget(self.pwm_info)
        layout.addSpacing(12)
        layout.addWidget(self.uart)
        layout.addLayout(form)
        layout.addWidget(self.uart_info)
        layout.addSpacing(12)
        spi_form = QFormLayout()
        spi_form.addRow("Fastest clock", self.spi_speed)
        spi_form.addRow("Mode", self.spi_mode)
        layout.addWidget(self.spi)
        layout.addLayout(spi_form)
        layout.addWidget(self.spi_info)
        layout.addSpacing(12)
        i2c_form = QFormLayout()
        i2c_form.addRow("Bus speed", self.i2c_speed)
        layout.addWidget(self.i2c)
        layout.addLayout(i2c_form)
        layout.addWidget(self.i2c_info)
        layout.addSpacing(12)
        layout.addWidget(self.adc_title)
        layout.addLayout(self.adc_layout)
        layout.addWidget(self.adc_info)
        layout.addStretch()
        self.tick.clicked.connect(self._edited)
        self.pwm.clicked.connect(self._pwm_toggled)
        self.frequency.valueChanged.connect(self._edited)
        self.uart.clicked.connect(self._edited)
        self.baud.activated.connect(self._edited)
        self.spi.clicked.connect(self._edited)
        self.spi_speed.activated.connect(self._edited)
        self.spi_mode.activated.connect(self._edited)
        self.i2c.clicked.connect(self._edited)
        self.i2c_speed.activated.connect(self._edited)
        self.rx_buffer.activated.connect(self._edited)
        self.baud.lineEdit().editingFinished.connect(self._baud_typed)

    def _pwm_toggled(self, on: bool) -> None:
        if on and not any(box.isChecked() for box, _ in self.channels.values()):
            self.channels["CH1"][0].setChecked(True)
        self._edited()

    def _baud_typed(self) -> None:
        if self.project and self.project.uart1 and self.baud.currentText() != str(self.project.uart1.baud):
            self._edited()

    def _show(self) -> None:
        f_master = compute_clock(self.chip, self.project.clock).f_master
        self.tick.setChecked(self.project.tick)
        tick = compute_tick(f_master) if self.project.tick else None
        self.tick_info.setText(
            f"Gives millis() and delay_ms(). Error {tick.error:+.3%}." if tick else "Gives millis() and delay_ms()."
        )
        self._show_pwm(f_master)
        self._show_adc(f_master)
        self._show_i2c(f_master)
        self._show_spi(f_master)
        uart = self.project.uart1
        self.uart.setChecked(uart is not None)
        self.baud.setEnabled(uart is not None)
        self.rx_buffer.setEnabled(uart is not None)
        if uart:
            self.rx_buffer.setCurrentIndex(self.rx_buffer.findData(uart.rx_buffer))
            self.baud.setEditText(str(uart.baud))
        baud = compute_baud(f_master, uart.baud) if uart else None
        pins = f"TX {self.chip.pin_for('UART1_TX')}, RX {self.chip.pin_for('UART1_RX')}, 8N1."
        self.uart_info.setText(f"{pins} Baud error {baud.error:+.2%}." if baud else pins)

    def _show_pwm(self, f_master: int) -> None:
        config = self.project.pwm
        self.pwm.setChecked(config is not None)
        for row in range(self.pwm_form.rowCount()):
            self.pwm_form.setRowVisible(row, config is not None)
        if config:
            self.frequency.setValue(config.frequency_hz)
        for name, (enabled, duty) in self.channels.items():
            on = config is not None and name in config.channels
            enabled.setText(f"{name}, {self.chip.pin_for(f'TIM2_{name}')}")
            enabled.setChecked(on)
            duty.setEnabled(on)
            if on:
                duty.setValue(config.channels[name])
        pwm = compute_pwm(f_master, config.frequency_hz) if config else None
        self.pwm_info.setText(f"{pwm.counts} duty steps at {pwm.frequency:.6g} Hz." if pwm else "")

    def _show_spi(self, f_master: int) -> None:
        spi = self.project.spi
        self.spi.setChecked(spi is not None)
        self.spi_speed.setEnabled(spi is not None)
        self.spi_mode.setEnabled(spi is not None)
        if spi:
            if self.spi_speed.findData(spi.max_hz) < 0:  # a value from an edited file
                self.spi_speed.addItem(format_hz(spi.max_hz), spi.max_hz)
            self.spi_speed.setCurrentIndex(self.spi_speed.findData(spi.max_hz))
            self.spi_mode.setCurrentIndex(self.spi_mode.findData(spi.mode))
        clock = compute_spi(f_master, spi.max_hz) if spi else None
        pins = ", ".join(f"{name} {self.chip.pin_for('SPI_' + name)}" for name in ("SCK", "MOSI", "MISO")) + "."
        self.spi_info.setText(f"{pins} Runs at {format_hz(round(clock.hz))}." if clock else pins)

    def _show_i2c(self, f_master: int) -> None:
        speed = self.project.i2c_hz
        self.i2c.setChecked(speed is not None)
        self.i2c_speed.setEnabled(speed is not None)
        if speed:
            self.i2c_speed.setCurrentIndex(self.i2c_speed.findData(speed))
        timing = compute_i2c(f_master, speed) if speed else None
        pins = f"SCL {self.chip.pin_for('I2C_SCL')}, SDA {self.chip.pin_for('I2C_SDA')}. Needs pull-up resistors."
        self.i2c_info.setText(f"{pins} Runs at {format_hz(round(timing.hz))}." if timing else pins)

    def _show_adc(self, f_master: int) -> None:
        if list(self.adc) != self.chip.adc_channels:
            for box in self.adc.values():
                self.adc_layout.removeWidget(box)
                box.deleteLater()
            self.adc = {name: QCheckBox(f"{name}, {self.chip.pin_for(name)}") for name in self.chip.adc_channels}
            for box in self.adc.values():
                self.adc_layout.addWidget(box)
                box.clicked.connect(self._edited)
        for name, box in self.adc.items():
            box.setChecked(name in self.project.adc)
        clock = compute_adc_clock(f_master, self.chip.adc_min_hz, self.chip.adc_max_hz) if self.project.adc else None
        self.adc_info.setText(f"10-bit, ADC clock {format_hz(round(clock.hz))}." if clock else "")

    def _store(self) -> None:
        self.project.tick = self.tick.isChecked()
        self.project.spi = SpiConfig(self.spi_speed.currentData(), self.spi_mode.currentData()) \
            if self.spi.isChecked() else None
        self.project.i2c_hz = self.i2c_speed.currentData() if self.i2c.isChecked() else None
        # a channel the chip does not have can only come from an edited file; keep it so the error stays visible
        unknown = [name for name in self.project.adc if name not in self.adc]
        self.project.adc = sorted([name for name, box in self.adc.items() if box.isChecked()] + unknown)
        channels = {name: duty.value() for name, (enabled, duty) in self.channels.items() if enabled.isChecked()}
        self.project.pwm = PwmConfig(self.frequency.value(), channels) if self.pwm.isChecked() else None
        text = self.baud.currentText()
        previous = self.project.uart1.baud if self.project.uart1 else 115200
        baud = int(text) if text.isdigit() and int(text) else previous
        self.project.uart1 = Uart1Config(baud, self.rx_buffer.currentData()) if self.uart.isChecked() else None
