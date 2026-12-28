"""TIM4 tick and UART1 baud rate arithmetic (RM0016, TIM4 and UART chapters)."""

from __future__ import annotations

from dataclasses import dataclass

TICK_HZ = 1000
# The tick interrupt costs roughly 50 cycles; below this it takes too much of the CPU.
MIN_CYCLES_PER_TICK = 200
BAUD_WARN = 0.01
BAUD_MAX = 0.025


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
