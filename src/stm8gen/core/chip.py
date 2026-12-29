"""Chip database: everything chip-specific lives in chips/*.json."""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources

from .errors import Stm8GenError


@dataclass(frozen=True)
class Pin:
    number: int
    name: str
    kind: str  # "io", "power" or "reset"
    pull_up: bool = False
    push_pull: bool = False
    fast: bool = False
    functions: tuple[str, ...] = ()
    remap: tuple[tuple[str, str], ...] = ()  # (AFR bit, function)

    @property
    def port(self) -> str:
        return self.name[1]

    @property
    def bit(self) -> int:
        return int(self.name[2])

    @property
    def mask(self) -> int:
        return 1 << self.bit


@dataclass(frozen=True)
class Chip:
    name: str
    package: str
    header: str
    flash_part: str
    stvp_device: str
    flash_bytes: int
    ram_bytes: int
    eeprom_bytes: int
    f_cpu_max: int
    hsi_hz: int
    hse_min_hz: int
    hse_max_hz: int
    adc_min_hz: int
    adc_max_hz: int
    registers: dict[str, int]
    irqs: dict[str, int]
    pins: dict[str, Pin]

    @property
    def adc_channels(self) -> list[str]:
        """Analog inputs that are available without remapping, such as AIN3."""
        return sorted(f for p in self.pins.values() for f in p.functions if f.startswith("AIN"))

    def pin_for(self, function: str) -> str:
        """Name of the pin that carries a function without remapping."""
        return next(p.name for p in self.pins.values() if function in p.functions)


def available_chips() -> list[str]:
    folder = resources.files("stm8gen") / "chips"
    return sorted(f.name[:-5].upper() for f in folder.iterdir() if f.name.endswith(".json"))


def load_chip(name: str) -> Chip:
    known = available_chips()
    if name.upper() not in known:
        raise Stm8GenError(f"unknown chip '{name}' (available: {', '.join(known)})")
    path = resources.files("stm8gen") / "chips" / f"{name.lower()}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    pins = {}
    for raw in data["pins"]:
        raw = dict(raw)
        raw["functions"] = tuple(raw.get("functions", ()))
        raw["remap"] = tuple(sorted(raw.get("remap", {}).items()))
        pin = Pin(**raw)
        pins[pin.name] = pin
    return Chip(
        name=data["name"],
        package=data["package"],
        header=data["header"],
        flash_part=data["flash_part"],
        stvp_device=data["stvp_device"],
        flash_bytes=data["flash_bytes"],
        ram_bytes=data["ram_bytes"],
        eeprom_bytes=data["eeprom_bytes"],
        f_cpu_max=data["f_cpu_max"],
        hsi_hz=data["hsi_hz"],
        hse_min_hz=data["hse_min_hz"],
        hse_max_hz=data["hse_max_hz"],
        adc_min_hz=data["adc_min_hz"],
        adc_max_hz=data["adc_max_hz"],
        registers={k: int(v, 16) for k, v in data["registers"].items()},
        irqs=data["irqs"],
        pins=pins,
    )
