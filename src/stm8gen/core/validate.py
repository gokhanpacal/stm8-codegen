"""Hardware rules: does this configuration work on this chip?"""

from __future__ import annotations

from .chip import Chip
from .clock import compute_clock
from .errors import Stm8GenError
from .peripherals import (
    BAUD_MAX,
    BAUD_WARN,
    I2C_MIN_MASTER,
    MIN_CYCLES_PER_TICK,
    PWM_WARN_COUNTS,
    TICK_HZ,
    compute_adc_clock,
    compute_baud,
    compute_i2c,
    compute_pwm,
    compute_spi,
    compute_tick,
)
from .project import Project


def pin_users(project: Project, chip: Chip) -> dict[str, list[str]]:
    """What uses each pin, apart from GPIO. More than one user is a conflict."""
    users: dict[str, list[str]] = {"PD1": ["SWIM (programming and debug)"]}

    def use(function: str, user: str) -> None:
        users.setdefault(chip.pin_for(function), []).append(user)

    if project.clock.source != "hsi":
        use("OSCIN", "the HSE clock input")
    if project.clock.source == "hse-crystal":
        use("OSCOUT", "the HSE crystal")
    if project.uart1:
        for function in ("UART1_TX", "UART1_RX"):
            use(function, function)
    if project.pwm:
        for channel in sorted(project.pwm.channels):
            use(f"TIM2_{channel}", f"TIM2_{channel} (PWM)")
    if project.i2c_hz:
        for function in ("I2C_SCL", "I2C_SDA"):
            use(function, function)
    if project.spi:
        for function in ("SPI_SCK", "SPI_MOSI", "SPI_MISO"):
            use(function, function)
    for channel in project.adc:
        if channel in chip.adc_channels:
            use(channel, f"{channel} (ADC)")
    return users


def validate(project: Project, chip: Chip) -> list[str]:
    """Raise Stm8GenError if the configuration is impossible; return warnings."""
    errors: list[str] = []
    warnings: list[str] = []
    clock = project.clock
    users = pin_users(project, chip)

    if clock.source == "hsi":
        if clock.hse_hz is not None:
            errors.append("clock: 'hse_hz' has no effect when source is hsi")
    else:
        if clock.hsi_div != 1:
            errors.append("clock: 'hsi_div' only applies when source is hsi")
        low = chip.hse_min_hz if clock.source == "hse-crystal" else 1
        if clock.hse_hz is None:
            errors.append("clock: 'hse_hz' is required when source is HSE")
        elif not low <= clock.hse_hz <= chip.hse_max_hz:
            errors.append(f"clock: 'hse_hz' must be between {low} and {chip.hse_max_hz}")
        if clock.source == "hse-external":
            warnings.append(
                "option byte OPT4: EXTCLK must be set to 1 for an external clock signal; "
                "the generated code does not program option bytes"
            )
    if not errors:  # the rest needs a valid clock
        tree = compute_clock(chip, clock)
        if tree.f_cpu > chip.f_cpu_max:
            errors.append(f"clock: CPU clock exceeds {chip.f_cpu_max} Hz")
        if project.tick:
            tick = compute_tick(tree.f_master)
            if tick is None or tree.f_cpu < MIN_CYCLES_PER_TICK * TICK_HZ:
                errors.append(f"TIM4: a 1 ms tick needs a CPU clock of at least {MIN_CYCLES_PER_TICK * TICK_HZ} Hz")
            elif tick.error:
                warnings.append(f"TIM4: the 1 ms tick runs {tick.error:+.3%} off with this clock")
        if project.pwm:
            pwm = compute_pwm(tree.f_master, project.pwm.frequency_hz)
            if not project.pwm.channels:
                errors.append("TIM2: PWM needs at least one channel")
            if pwm is None:
                errors.append(f"TIM2: {project.pwm.frequency_hz} Hz PWM is out of range at {tree.f_master} Hz")
            elif pwm.counts < PWM_WARN_COUNTS:
                warnings.append(f"TIM2: only {pwm.counts} duty steps at {pwm.frequency:.6g} Hz with this clock")
        if project.adc and not compute_adc_clock(tree.f_master, chip.adc_min_hz, chip.adc_max_hz):
            errors.append(f"ADC1: needs a peripheral clock of at least {2 * chip.adc_min_hz} Hz")
        if project.i2c_hz and not compute_i2c(tree.f_master, project.i2c_hz):
            errors.append(
                f"I2C: {project.i2c_hz} Hz needs a peripheral clock of at least {I2C_MIN_MASTER[project.i2c_hz]} Hz"
            )
        if project.spi and not compute_spi(tree.f_master, project.spi.max_hz):
            errors.append(f"SPI: the slowest clock at {tree.f_master} Hz is {tree.f_master / 256:.6g} Hz")
        if project.uart1:
            baud = compute_baud(tree.f_master, project.uart1.baud)
            if baud is None:
                errors.append(f"UART1: {project.uart1.baud} baud is out of range at {tree.f_master} Hz")
            elif abs(baud.error) > BAUD_MAX:
                errors.append(f"UART1: {project.uart1.baud} baud would be {baud.error:+.2%} off with this clock")
            elif abs(baud.error) > BAUD_WARN:
                warnings.append(f"UART1: {project.uart1.baud} baud is {baud.error:+.2%} off with this clock")

    for channel in project.adc:
        if channel not in chip.adc_channels:
            errors.append(f"ADC1: {chip.name} has no {channel} (available: {', '.join(chip.adc_channels)})")
    for name, names in users.items():
        if len(names) > 1:
            errors.append(f"pin {name}: used by both {' and '.join(names)}")

    labels: dict[str, str] = {}
    edges: dict[str, str] = {}  # port -> first pin with an interrupt
    for name, cfg in project.pins.items():
        pin = chip.pins.get(name)
        if pin is None or pin.kind != "io":
            errors.append(f"pin {name}: not an I/O pin on {chip.name}")
            continue
        if name in users:
            errors.append(f"pin {name}: already used by {' and '.join(users[name])}")
        if cfg.mode == "input-pullup" and not pin.pull_up:
            errors.append(f"pin {name}: has no internal pull-up; use input-floating")
        if cfg.mode == "output-pp" and not pin.push_pull:
            errors.append(f"pin {name}: is true open-drain; use output-od")
        if cfg.speed == "fast" and not pin.fast:
            errors.append(f"pin {name}: does not support fast output")
        if cfg.interrupt:
            first = edges.setdefault(pin.port, name)
            if project.pins[first].interrupt != cfg.interrupt:
                errors.append(
                    f"pin {name}: interrupt edge '{cfg.interrupt}' differs from {first} "
                    f"('{project.pins[first].interrupt}'); all pins of port {pin.port} share one edge setting"
                )
        if cfg.label:
            if cfg.label in labels:
                errors.append(f"pin {name}: label {cfg.label} is already used by {labels[cfg.label]}")
            labels.setdefault(cfg.label, name)

    if errors:
        raise Stm8GenError(*errors)
    return warnings
