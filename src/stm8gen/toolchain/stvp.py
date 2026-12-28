"""Programs the chip over ST-Link with ST's STVP command line tool (Windows)."""

from __future__ import annotations

import shutil
from pathlib import Path

from ..core.chip import Chip
from ..core.errors import Stm8GenError
from .process import program_files, run


def find_stvp() -> Path:
    found = shutil.which("STVP_CmdLine")
    if found:
        return Path(found)
    for path in program_files("STMicroelectronics", "st_toolset", "stvp", "STVP_CmdLine.exe"):
        if path.is_file():
            return path
    raise Stm8GenError("STVP not found. It is part of ST Visual Develop (STVD) from st.com")


def flash(hex_path: Path, chip: Chip) -> str:
    """Write and verify program memory; option bytes and EEPROM are left alone."""
    stvp = find_stvp()
    _, output = run(
        [
            str(stvp), "-BoardName=ST-LINK", "-Port=USB", "-ProgMode=SWIM", f"-Device={chip.stvp_device}",
            "-no_loop", "-no_log", "-verbose", "-no_progress", "-no_erase",
            "-no_progData", "-no_progOption", "-verif", f"-FileProg={hex_path.resolve()}",
        ],
        stvp.parent,
        60,
    )  # fmt: skip
    # The exit code is no use: -verif also compares EEPROM with a blank image and fails there.
    if "Verifying PROGRAM MEMORY succeeds" in output:
        return output
    if "Cannot communicate with the device" in output:
        raise Stm8GenError(
            "the chip does not answer. Check SWIM, NRST and GND, and that the chip gets at least 2.95 V"
        )
    errors = [line.split("ERROR :", 1)[1].strip() for line in output.splitlines() if "ERROR :" in line]
    raise Stm8GenError(f"programming failed: {errors[0] if errors else output.strip()[-300:]}")
