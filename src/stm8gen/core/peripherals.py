"""TIM4 tick, UART1 baud rate and TIM2 PWM and ADC clock arithmetic (RM0016)."""

from __future__ import annotations

from dataclasses import dataclass

TICK_HZ = 1000
# The tick interrupt costs roughly 50 cycles; below this it takes too much of the CPU.
MIN_CYCLES_PER_TICK = 200
BAUD_WARN = 0.01
BAUD_MAX = 0.025
ADC_DIVIDERS = (2, 3, 4, 6, 8, 10, 12, 18)  # index is SPSEL
ADC_WAKEUP_US = 7
PWM_MIN_COUNTS = 10
PWM_WARN_COUNTS = 100  # below this a duty step is coarser than 1%


@dataclass(frozen=True)
class Tick:
    pscr: int  # prescaler is 2^pscr
    arr: int
    error: float  # relative to 1 kHz


@dataclass(frozen=True)
class Baud:
    brr1: int
    brr2: int
    error: float


@dataclass(frozen=True)
class Pwm:
    pscr: int  # prescaler is 2^pscr
    counts: int  # per period; ARR is counts - 1
    frequency: float

    def compare(self, duty: float) -> int:
        """Compare value for a duty cycle in percent."""
        return round(self.counts * duty / 100)


def compute_pwm(f_master: int, frequency_hz: int) -> Pwm | None:
    """Setting with the finest duty steps; None if the frequency is out of range."""
    for pscr in range(16):
        counts = round(f_master / (frequency_hz << pscr))
        # at most 65535, so that a compare value of counts (100%) still fits
        if counts <= 0xFFFF:
            if counts < PWM_MIN_COUNTS:
                return None
            return Pwm(pscr, counts, f_master / (counts << pscr))
    return None


@dataclass(frozen=True)
class AdcClock:
    spsel: int
    divider: int
    hz: float


def compute_adc_clock(f_master: int, min_hz: int, max_hz: int) -> AdcClock | None:
    """Fastest ADC clock within its limits, or None."""
    for spsel, divider in enumerate(ADC_DIVIDERS):
        hz = f_master / divider
        if hz <= max_hz:
            return AdcClock(spsel, divider, hz) if hz >= min_hz else None
    return None


def compute_tick(f_master: int) -> Tick | None:
    """Most accurate setting for 1 kHz, smallest prescaler on a tie; None if out of range."""
    best = None
    for pscr in range(8):
        counts = round(f_master / (TICK_HZ << pscr))
        if 2 <= counts <= 256:
            tick = Tick(pscr, counts - 1, f_master / (counts << pscr) / TICK_HZ - 1)
            if best is None or abs(tick.error) < abs(best.error):
                best = tick
    return best


def compute_baud(f_master: int, baud: int) -> Baud | None:
    """BRR values, or None if the divider is outside 16..65535."""
    div = round(f_master / baud)
    if not 16 <= div <= 0xFFFF:
        return None
    # BRR1 holds div[11:4]; BRR2 holds div[15:12] and div[3:0]
    return Baud((div >> 4) & 0xFF, ((div >> 8) & 0xF0) | (div & 0x0F), f_master / div / baud - 1)
