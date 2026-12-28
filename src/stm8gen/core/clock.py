"""Clock tree arithmetic and register values (RM0016, CLK chapter)."""

from __future__ import annotations

from dataclasses import dataclass

from .chip import Chip
from .project import ClockConfig


@dataclass(frozen=True)
class ClockTree:
    f_master: int
    f_cpu: int
    ckdivr: int


def compute_clock(chip: Chip, cfg: ClockConfig) -> ClockTree:
    if cfg.source == "hsi":
        f_master = chip.hsi_hz // cfg.hsi_div
    else:
        f_master = cfg.hse_hz or 0
    # CKDIVR: HSIDIV[1:0] in bits 4:3, CPUDIV[2:0] in bits 2:0, both log2
    ckdivr = ((cfg.hsi_div.bit_length() - 1) << 3) | (cfg.cpu_div.bit_length() - 1)
    return ClockTree(f_master, f_master // cfg.cpu_div, ckdivr)
