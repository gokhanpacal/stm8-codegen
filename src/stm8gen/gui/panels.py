"""Settings panels. Each edits the Project in place and emits changed."""

from __future__ import annotations

from PySide6.QtCore import QRegularExpression, Qt, Signal
from PySide6.QtGui import QIntValidator, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core.chip import Chip
from ..core.clock import compute_clock
from ..core.peripherals import compute_adc_clock, compute_baud, compute_i2c, compute_pwm, compute_spi, compute_tick
from ..core.project import I2C_SPEEDS, PWM_CHANNELS, RX_BUFFERS, PinConfig, Project, PwmConfig, SpiConfig, Uart1Config
from .i18n import number, tr
from .widgets import Section

MODES = {
    None: "Not used",
    "input-floating": "Input, floating",
    "input-pullup": "Input, pull-up",
    "output-pp": "Output, push-pull",
    "output-od": "Output, open-drain",
}
INTERRUPTS = {None: "None", "falling": "Falling edge", "rising": "Rising edge", "both": "Both edges"}
SPI_MODES = {
    0: "0: idle low, first edge",
    1: "1: idle low, second edge",
    2: "2: idle high, first edge",
    3: "3: idle high, second edge",
}
SPI_SPEEDS = (8_000_000, 4_000_000, 2_000_000, 1_000_000, 500_000, 250_000, 125_000)
SOURCES = {
    "hsi": "Internal 16 MHz (HSI)",
    "hse-crystal": "External crystal (HSE)",
    "hse-external": "External clock signal (HSE)",
}


def format_hz(hz: int) -> str:
    for unit, size in (("MHz", 1_000_000), ("kHz", 1_000)):
        if hz >= size:
            return f"{number(f'{hz / size:.6g}')} {unit}"
    return f"{hz} Hz"


def _fill(combo: QComboBox, items: dict) -> QComboBox:
    for data, text in items.items():
        combo.addItem(tr(text), data)
    return combo


def _note() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setObjectName("muted")
    return label


def _form() -> QFormLayout:
    form = QFormLayout()
    form.setHorizontalSpacing(14)
    form.setVerticalSpacing(8)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form


def section_of(function: str) -> str | None:
    """The peripheral section that sets up a pin function."""
    if function.startswith("AIN"):
        return "ADC"
    if function.startswith("TIM2_CH"):
        return "PWM"
    prefix = function.split("_")[0]
    return {"UART1": "UART1", "SPI": "SPI", "I2C": "I2C"}.get(prefix) if not function.endswith(("_NSS", "_CK")) else None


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
    peripheral_requested = Signal(str)

    def __init__(self):
        super().__init__()
        self.pin: str | None = None
        self.reserved: dict[str, str] = {}
        self.title = QLabel()
        self.title.setObjectName("title")
        self.info = _note()
        self.mode = _fill(QComboBox(), MODES)
        self.label = QLineEdit()
        self.label.setPlaceholderText("LED")
        self.label.setMaxLength(32)
        self.label.setValidator(QRegularExpressionValidator(QRegularExpression("[A-Za-z][A-Za-z0-9_]*")))
        self.initial = _fill(QComboBox(), {"low": "Low", "high": "High"})
        self.speed = _fill(QComboBox(), {"slow": "Slow, 2 MHz", "fast": "Fast, 10 MHz"})
        self.interrupt = _fill(QComboBox(), INTERRUPTS)
        self.interrupt.setToolTip(tr("All pins of one port share the same edge setting"))
        self.form = _form()
        self.form.addRow(tr("Mode"), self.mode)
        self.form.addRow(tr("Label"), self.label)
        self.form.addRow(tr("Start level"), self.initial)
        self.form.addRow(tr("Speed"), self.speed)
        self.form.addRow(tr("Interrupt"), self.interrupt)
        self.shortcut_title = QLabel(tr("Peripherals on this pin"))
        self.shortcut_title.setObjectName("sectionTitle")
        self.shortcuts = QHBoxLayout()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.info)
        layout.addLayout(self.form)
        layout.addSpacing(8)
        layout.addWidget(self.shortcut_title)
        layout.addLayout(self.shortcuts)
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

    def _show_shortcuts(self, functions: list[str]) -> None:
        while self.shortcuts.count():
            if widget := self.shortcuts.takeAt(0).widget():
                widget.hide()
                widget.deleteLater()
        names = [name for name in dict.fromkeys(map(section_of, functions)) if name]
        self.shortcut_title.setVisible(bool(names))
        for name in names:
            button = QPushButton(name)
            button.setToolTip(tr("Show the settings of {}", name))
            button.clicked.connect(lambda _checked=False, name=name: self.peripheral_requested.emit(name))
            self.shortcuts.addWidget(button)
        self.shortcuts.addStretch()

    def _show(self) -> None:
        pin = self.chip.pins.get(self.pin or "")
        self._show_shortcuts(pin.functions if pin else [])
        if not pin:
            self.title.setText(tr("No pin selected"))
            self.info.setText(tr("Click a pin on the chip."))
            for row in range(self.form.rowCount()):
                self.form.setRowVisible(row, False)
            return
        cfg = self.project.pins.get(pin.name)
        user = self.reserved.get(pin.name)
        self.title.setText(f"{pin.name}, {tr('pin {}', pin.number)}")
        lines = []
        if user:
            lines.append(tr("Used by {}.", user))
            if cfg:
                lines.append(tr("It is also set up as GPIO: set the mode to Not used, or turn the other use off."))
        elif pin.kind == "io" and not pin.push_pull:
            lines.append(tr("True open-drain: needs an external pull-up to go high."))
        if pin.kind != "io":
            lines.append(tr("Power supply pin.") if pin.kind == "power" else tr("Reset pin."))
        if pin.functions:
            lines.append(tr("Functions: {}", ", ".join(pin.functions)))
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
        self.hse.setKeyboardTracking(False)
        self.hsi_div = _fill(QComboBox(), {d: f"/ {d}" for d in (1, 2, 4, 8)})
        self.cpu_div = _fill(QComboBox(), {1 << n: f"/ {1 << n}" for n in range(8)})
        self.master, self.cpu = QLabel(), QLabel()
        self.form = _form()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.addLayout(self.form)
        layout.addStretch()
        self.form.addRow(tr("Source"), self.source)
        self.form.addRow(tr("HSE frequency"), self.hse)
        self.form.addRow(tr("HSI divider"), self.hsi_div)
        self.form.addRow(tr("Peripheral clock"), self.master)
        self.form.addRow(tr("CPU divider"), self.cpu_div)
        self.form.addRow(tr("CPU clock"), self.cpu)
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
        self.sections = {
            "TIM4": Section(tr("1 ms tick")),
            "PWM": Section("PWM"),
            "UART1": Section("UART1"),
            "SPI": Section(tr("SPI master")),
            "I2C": Section(tr("I2C master")),
            "ADC": Section(tr("ADC inputs"), switch=False),
        }
        self.tick, self.pwm, self.uart, self.spi, self.i2c = (
            self.sections[name].switch for name in ("TIM4", "PWM", "UART1", "SPI", "I2C")
        )
        self.tick_info, self.pwm_info, self.uart_info, self.spi_info, self.i2c_info, self.adc_info = (
            _note() for _ in range(6)
        )
        self.frequency = QSpinBox()
        self.frequency.setRange(1, 1_000_000)
        self.frequency.setValue(1000)
        self.frequency.setSuffix(" Hz")
        self.frequency.setKeyboardTracking(False)
        self.channels: dict[str, tuple[QCheckBox, QDoubleSpinBox]] = {}
        self.pwm_form = _form()
        self.pwm_form.addRow(tr("Frequency"), self.frequency)
        for name in PWM_CHANNELS:
            enabled, duty = QCheckBox(name), QDoubleSpinBox()
            duty.setRange(0, 100)
            duty.setValue(50)
            duty.setSuffix(" %")
            duty.setKeyboardTracking(False)
            duty.setAccessibleName(tr("{} duty", name))
            duty.setToolTip(tr("{} duty", name))
            self.channels[name] = enabled, duty
            self.pwm_form.addRow(enabled, duty)
            enabled.clicked.connect(self._edited)
            duty.valueChanged.connect(self._edited)
        self.spi_speed = _fill(QComboBox(), {hz: format_hz(hz) for hz in SPI_SPEEDS})
        self.spi_speed.setCurrentIndex(self.spi_speed.findData(1_000_000))
        self.spi_mode = _fill(QComboBox(), SPI_MODES)
        self.i2c_speed = _fill(QComboBox(), {hz: format_hz(hz) for hz in I2C_SPEEDS})
        self.adc_layout = QVBoxLayout()
        self.adc: dict[str, QCheckBox] = {}  # made for the chip in _show_adc
        self.baud = QComboBox()
        self.baud.setEditable(True)
        self.baud.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.baud.addItems([str(b) for b in (9600, 19200, 38400, 57600, 115200, 230400)])
        self.baud.setCurrentText("115200")
        self.baud.setValidator(QIntValidator(1, 2_000_000))
        self.rx_buffer = _fill(QComboBox(), {n: tr("{} bytes", n) if n else tr("None") for n in RX_BUFFERS})
        self.rx_buffer.setCurrentIndex(self.rx_buffer.findData(Uart1Config.rx_buffer))
        self.rx_buffer.setToolTip(tr("Keeps received bytes in RAM until your program reads them"))
        uart_form, spi_form, i2c_form = _form(), _form(), _form()
        uart_form.addRow(tr("Baud rate"), self.baud)
        uart_form.addRow(tr("Receive buffer"), self.rx_buffer)
        spi_form.addRow(tr("Fastest clock"), self.spi_speed)
        spi_form.addRow(tr("Mode"), self.spi_mode)
        i2c_form.addRow(tr("Bus speed"), self.i2c_speed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(7)
        contents = {
            "TIM4": (None, self.tick_info), "PWM": (self.pwm_form, self.pwm_info),
            "UART1": (uart_form, self.uart_info), "SPI": (spi_form, self.spi_info),
            "I2C": (i2c_form, self.i2c_info), "ADC": (self.adc_layout, self.adc_info),
        }  # fmt: skip
        for name, (form, info) in contents.items():
            section = self.sections[name]
            if form:
                section.content.addLayout(form)
            section.content.addWidget(info)
            section.opened.connect(lambda name=name: self._opened(name))
            layout.addWidget(section)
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

    def _opened(self, name: str) -> None:
        for other, section in self.sections.items():  # one at a time keeps the list short
            if other != name:
                section.set_open(False)

    def open_section(self, name: str) -> None:
        self.sections[name].set_open(True)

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
        info = tr("Gives millis() and delay_ms().")
        self.tick_info.setText(f"{info} {tr('Error {}.', number(f'{tick.error:+.3%}'))}" if tick else info)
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
        self.uart_info.setText(f"{pins} {tr('Baud error {}.', number(f'{baud.error:+.2%}'))}" if baud else pins)
        self._show_headers()

    def _show_headers(self) -> None:
        project, pin = self.project, self.chip.pin_for
        used = {
            "TIM4": ("TIM4", project.tick),
            "PWM": ("TIM2", project.pwm),
            "UART1": (f"{pin('UART1_TX')} {pin('UART1_RX')}", project.uart1),
            "SPI": (" ".join(pin(f"SPI_{name}") for name in ("SCK", "MOSI", "MISO")), project.spi),
            "I2C": (f"{pin('I2C_SCL')} {pin('I2C_SDA')}", project.i2c_hz),
            "ADC": (tr("{} on", len(project.adc)) if project.adc else "ADC1", project.adc),
        }
        for name, (hint, on) in used.items():
            self.sections[name].hint.setText(hint)
            self.sections[name].set_active(bool(on))

    def _show_pwm(self, f_master: int) -> None:
        config = self.project.pwm
        self.pwm.setChecked(config is not None)
        self.frequency.setEnabled(config is not None)
        if config:
            self.frequency.setValue(config.frequency_hz)
        for name, (enabled, duty) in self.channels.items():
            on = config is not None and name in config.channels
            enabled.setText(f"{name}, {self.chip.pin_for(f'TIM2_{name}')}")
            enabled.setChecked(on)
            enabled.setEnabled(config is not None)
            duty.setEnabled(on)
            if on:
                duty.setValue(config.channels[name])
        pwm = compute_pwm(f_master, config.frequency_hz) if config else None
        self.pwm_info.setText(tr("{} duty steps at {} Hz.", pwm.counts, number(f"{pwm.frequency:.6g}")) if pwm else "")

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
        self.spi_info.setText(f"{pins} {tr('Runs at {}.', format_hz(round(clock.hz)))}" if clock else pins)

    def _show_i2c(self, f_master: int) -> None:
        speed = self.project.i2c_hz
        self.i2c.setChecked(speed is not None)
        self.i2c_speed.setEnabled(speed is not None)
        if speed:
            self.i2c_speed.setCurrentIndex(self.i2c_speed.findData(speed))
        timing = compute_i2c(f_master, speed) if speed else None
        pins = f"SCL {self.chip.pin_for('I2C_SCL')}, SDA {self.chip.pin_for('I2C_SDA')}. {tr('Needs pull-up resistors.')}"
        self.i2c_info.setText(f"{pins} {tr('Runs at {}.', format_hz(round(timing.hz)))}" if timing else pins)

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
        self.adc_info.setText(tr("10-bit, ADC clock {}.", format_hz(round(clock.hz))) if clock else "")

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
