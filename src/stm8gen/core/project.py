"""Project file model. Parsing checks shape and types; validate.py checks the hardware."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import Stm8GenError

SCHEMA = 1
CLOCK_SOURCES = ("hsi", "hse-crystal", "hse-external")
PWM_CHANNELS = ("CH1", "CH2", "CH3")
I2C_SPEEDS = (100_000, 400_000)
RX_BUFFERS = (0, 16, 32, 64, 128)  # 0: no buffer, no interrupt
PIN_INTERRUPTS = ("rising", "falling", "both")
PIN_MODES = ("input-floating", "input-pullup", "output-pp", "output-od")


@dataclass
class ClockConfig:
    source: str = "hsi"
    hse_hz: int | None = None
    hsi_div: int = 1
    cpu_div: int = 1


@dataclass
class PinConfig:
    mode: str
    label: str | None = None
    initial: str = "low"
    speed: str = "slow"
    interrupt: str | None = None  # edge, inputs only

    @property
    def is_output(self) -> bool:
        return self.mode.startswith("output")


@dataclass
class Uart1Config:
    baud: int
    rx_buffer: int = 32  # bytes


@dataclass
class SpiConfig:
    max_hz: int
    mode: int = 0  # CPOL * 2 + CPHA


@dataclass
class PwmConfig:
    frequency_hz: int
    channels: dict[str, float] = field(default_factory=dict)  # start duty in percent


@dataclass
class Project:
    name: str
    chip: str
    clock: ClockConfig = field(default_factory=ClockConfig)
    pins: dict[str, PinConfig] = field(default_factory=dict)
    tick: bool = False  # TIM4 as 1 ms time base
    uart1: Uart1Config | None = None
    pwm: PwmConfig | None = None  # TIM2
    adc: list[str] = field(default_factory=list)  # channels, such as AIN3
    i2c_hz: int | None = None  # bus speed
    spi: SpiConfig | None = None


def _check_keys(data, allowed: set[str], required: set[str], where: str) -> list[str]:
    if not isinstance(data, dict):
        return [f"{where}: expected an object"]
    errors = [f"{where}: unknown key '{k}'" for k in sorted(set(data) - allowed)]
    errors += [f"{where}: missing key '{k}'" for k in sorted(required - set(data))]
    return errors


def _choice(data: dict, key: str, choices: tuple, where: str) -> list[str]:
    # type check too: in Python True == 1, so `True in (1, 2)` would pass
    if key in data and not any(type(data[key]) is type(c) and data[key] == c for c in choices):
        return [f"{where}: '{key}' must be one of {', '.join(map(str, choices))}"]
    return []


def parse_project(data) -> Project:
    errors = _check_keys(
        data, {"schema", "name", "chip", "clock", "pins", "peripherals"}, {"schema", "name", "chip"}, "project"
    )
    if errors:
        raise Stm8GenError(*errors)
    errors += _choice(data, "schema", (SCHEMA,), "project")
    if not isinstance(data["name"], str) or not re.fullmatch(r"[A-Za-z0-9_-]+", data["name"]):
        errors.append("project: 'name' may only contain letters, digits, '-' and '_'")
    if not isinstance(data["chip"], str):
        errors.append("project: 'chip' must be a string")

    clock = data.get("clock", {})
    clock_errors = _check_keys(clock, {"source", "hse_hz", "hsi_div", "cpu_div"}, set(), "clock")
    if not clock_errors:
        clock_errors += _choice(clock, "source", CLOCK_SOURCES, "clock")
        clock_errors += _choice(clock, "hsi_div", (1, 2, 4, 8), "clock")
        clock_errors += _choice(clock, "cpu_div", (1, 2, 4, 8, 16, 32, 64, 128), "clock")
        if "hse_hz" in clock and type(clock["hse_hz"]) is not int:
            clock_errors.append("clock: 'hse_hz' must be an integer")
    errors += clock_errors

    pins = data.get("pins", {})
    if not isinstance(pins, dict):
        errors.append("pins: expected an object")
        pins = {}
    for name, cfg in pins.items():
        where = f"pin {name}"
        pin_errors = _check_keys(cfg, {"mode", "label", "initial", "speed", "interrupt"}, {"mode"}, where)
        if not pin_errors:
            pin_errors += _choice(cfg, "mode", PIN_MODES, where)
            pin_errors += _choice(cfg, "initial", ("low", "high"), where)
            pin_errors += _choice(cfg, "speed", ("slow", "fast"), where)
            pin_errors += _choice(cfg, "interrupt", PIN_INTERRUPTS, where)
            label = cfg.get("label")
            if label is not None and not (
                isinstance(label, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", label)
            ):
                pin_errors.append(f"{where}: 'label' must look like LED or STATUS_LED")
            if str(cfg["mode"]).startswith("input"):
                pin_errors += [
                    f"{where}: '{k}' only applies to outputs" for k in ("initial", "speed") if k in cfg
                ]
            elif "interrupt" in cfg:
                pin_errors.append(f"{where}: 'interrupt' only applies to inputs")
        errors += pin_errors

    peripherals = data.get("peripherals", {})
    tim4 = uart1 = pwm = i2c = spi = None
    adc: list[str] = []
    peripheral_errors = _check_keys(peripherals, {"ADC1", "I2C", "SPI", "TIM2", "TIM4", "UART1"}, set(), "peripherals")
    if not peripheral_errors:
        if "ADC1" in peripherals:
            adc_errors = _check_keys(peripherals["ADC1"], {"channels"}, {"channels"}, "ADC1")
            if not adc_errors:
                adc = peripherals["ADC1"]["channels"]
                if not isinstance(adc, list) or not all(isinstance(c, str) for c in adc):
                    adc_errors = ["ADC1: 'channels' must be a list of names such as AIN3"]
                elif len(set(adc)) != len(adc):
                    adc_errors = ["ADC1: a channel is listed twice"]
            peripheral_errors += adc_errors
        if "I2C" in peripherals:
            i2c = peripherals["I2C"]
            i2c_errors = _check_keys(i2c, {"speed_hz"}, {"speed_hz"}, "I2C")
            peripheral_errors += i2c_errors or _choice(i2c, "speed_hz", I2C_SPEEDS, "I2C")
        if "SPI" in peripherals:
            spi = peripherals["SPI"]
            spi_errors = _check_keys(spi, {"max_hz", "mode"}, {"max_hz"}, "SPI")
            if not spi_errors:
                if type(spi["max_hz"]) is not int or spi["max_hz"] <= 0:
                    spi_errors.append("SPI: 'max_hz' must be a positive integer")
                spi_errors += _choice(spi, "mode", (0, 1, 2, 3), "SPI")
            peripheral_errors += spi_errors
        if "TIM2" in peripherals:
            pwm, pwm_errors = _parse_pwm(peripherals["TIM2"])
            peripheral_errors += pwm_errors
        if "TIM4" in peripherals:
            tim4 = peripherals["TIM4"]
            tim4_errors = _check_keys(tim4, {"mode"}, {"mode"}, "TIM4")
            peripheral_errors += tim4_errors or _choice(tim4, "mode", ("tick-1ms",), "TIM4")
        if "UART1" in peripherals:
            uart1 = peripherals["UART1"]
            uart_errors = _check_keys(uart1, {"baud", "rx_buffer"}, {"baud"}, "UART1")
            if not uart_errors and (type(uart1["baud"]) is not int or uart1["baud"] <= 0):
                uart_errors = ["UART1: 'baud' must be a positive integer"]
            peripheral_errors += uart_errors or _choice(uart1, "rx_buffer", RX_BUFFERS, "UART1")
    errors += peripheral_errors

    if errors:
        raise Stm8GenError(*errors)
    return Project(
        name=data["name"],
        chip=data["chip"],
        clock=ClockConfig(**clock),
        pins={name: PinConfig(**cfg) for name, cfg in pins.items()},
        tick=tim4 is not None,
        uart1=Uart1Config(**uart1) if uart1 else None,
        pwm=pwm,
        adc=sorted(adc),
        i2c_hz=i2c["speed_hz"] if i2c else None,
        spi=SpiConfig(**spi) if spi else None,
    )


def project_to_dict(project: Project) -> dict:
    """The inverse of parse_project; settings at their default are left out for pins."""
    clock = project.clock
    data = {
        "schema": SCHEMA,
        "name": project.name,
        "chip": project.chip,
        "clock": {"source": clock.source},
        "pins": {},
    }
    if clock.hse_hz is not None:
        data["clock"]["hse_hz"] = clock.hse_hz
    if clock.source == "hsi":
        data["clock"]["hsi_div"] = clock.hsi_div
    data["clock"]["cpu_div"] = clock.cpu_div
    for name, cfg in sorted(project.pins.items()):
        pin = {"label": cfg.label} if cfg.label else {}
        pin["mode"] = cfg.mode
        if cfg.is_output and cfg.initial != "low":
            pin["initial"] = cfg.initial
        if cfg.is_output and cfg.speed != "slow":
            pin["speed"] = cfg.speed
        if not cfg.is_output and cfg.interrupt:
            pin["interrupt"] = cfg.interrupt
        data["pins"][name] = pin
    peripherals = {}
    if project.adc:
        peripherals["ADC1"] = {"channels": sorted(project.adc)}
    if project.i2c_hz:
        peripherals["I2C"] = {"speed_hz": project.i2c_hz}
    if project.spi:
        peripherals["SPI"] = {"max_hz": project.spi.max_hz, "mode": project.spi.mode}
    if project.pwm:
        peripherals["TIM2"] = {
            "mode": "pwm",
            "frequency_hz": project.pwm.frequency_hz,
            "channels": {name: {"duty": duty} for name, duty in sorted(project.pwm.channels.items())},
        }
    if project.tick:
        peripherals["TIM4"] = {"mode": "tick-1ms"}
    if project.uart1:
        peripherals["UART1"] = {"baud": project.uart1.baud, "rx_buffer": project.uart1.rx_buffer}
    if peripherals:
        data["peripherals"] = peripherals
    return data


def save_project(project: Project, path: Path) -> None:
    data = project_to_dict(project)
    parse_project(data)  # never write a file that cannot be opened again
    try:
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    except OSError as exc:
        raise Stm8GenError(f"cannot write {path}: {exc}") from exc


def _parse_pwm(data) -> tuple[PwmConfig | None, list[str]]:
    keys = {"mode", "frequency_hz", "channels"}
    errors = _check_keys(data, keys, keys, "TIM2")
    if errors:
        return None, errors
    errors += _choice(data, "mode", ("pwm",), "TIM2")
    if type(data["frequency_hz"]) is not int or data["frequency_hz"] <= 0:
        errors.append("TIM2: 'frequency_hz' must be a positive integer")
    channels = {}
    channel_errors = _check_keys(data["channels"], set(PWM_CHANNELS), set(), "TIM2 channels")
    if not channel_errors:
        for name, channel in data["channels"].items():
            where = f"TIM2 {name}"
            problems = _check_keys(channel, {"duty"}, {"duty"}, where)
            if not problems and (type(channel["duty"]) not in (int, float) or not 0 <= channel["duty"] <= 100):
                problems = [f"{where}: 'duty' must be a number from 0 to 100"]
            if not problems:
                channels[name] = channel["duty"]
            channel_errors += problems
    errors += channel_errors
    return (None, errors) if errors else (PwmConfig(data["frequency_hz"], channels), [])


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Stm8GenError(f"'{key}' is defined twice in the project file")
        result[key] = value
    return result


def load_project(path: Path) -> Project:
    try:
        text = path.read_text(encoding="utf-8-sig")
        data = json.loads(text, object_pairs_hook=_no_duplicates)
    except (OSError, UnicodeDecodeError) as exc:
        raise Stm8GenError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise Stm8GenError(f"{path}:{exc.lineno}: invalid JSON: {exc.msg}") from exc
    return parse_project(data)
