"""Builds a generated project with SDCC."""

from __future__ import annotations

import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from ..core.chip import Chip
from ..core.errors import Stm8GenError
from .process import program_files, run

FLASH_START = 0x8000
CFLAGS = ["-mstm8", "--std-c99", "--opt-code-size"]

_MESSAGE = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+):(?:\d+:)? (?P<kind>fatal error|syntax error|error|warning)\b(?: \d+)?:? ?(?P<text>.*)$"
)
_LINKER = re.compile(r"^\?ASlink-(?P<kind>\w+)-(?P<text>.*)$")


@dataclass(frozen=True)
class Diagnostic:
    severity: str  # "error" or "warning"
    message: str
    file: str | None = None
    line: int | None = None

    def __str__(self) -> str:
        where = f"{self.file}:{self.line}: " if self.file else ""
        return f"{where}{self.severity}: {self.message}"


@dataclass
class BuildResult:
    ok: bool
    output: str
    diagnostics: list[Diagnostic] = field(default_factory=list)
    hex_path: Path | None = None
    flash_used: int = 0


def find_sdcc() -> str:
    found = shutil.which("sdcc")
    if found:
        return found
    for path in program_files("SDCC", "bin", "sdcc.exe"):
        if path.is_file():
            return str(path)
    raise Stm8GenError("SDCC not found. Install it from https://sdcc.sourceforge.net and add it to PATH")


def parse_output(output: str) -> list[Diagnostic]:
    found = []
    for line in output.splitlines():
        if match := _MESSAGE.match(line):
            severity = "warning" if match["kind"] == "warning" else "error"
            text = match["text"] if match["kind"] != "syntax error" else f"syntax error: {match['text']}"
            found.append(Diagnostic(severity, text, match["file"], int(match["line"])))
        elif match := _LINKER.match(line):
            # SDCC calls undefined symbols a warning but still fails the link
            fatal = match["kind"] == "Error" or match["text"].startswith("Undefined")
            found.append(Diagnostic("error" if fatal else "warning", match["text"]))
    return found


def hex_addresses(text: str) -> set[int]:
    addresses: set[int] = set()
    base = 0
    for line in text.split():
        raw = bytes.fromhex(line[1:])
        count, address, kind = raw[0], raw[1] << 8 | raw[2], raw[3]
        if kind == 0:
            addresses.update(range(base + address, base + address + count))
        elif kind == 4:
            base = int.from_bytes(raw[4:6], "big") << 16
    return addresses


def check_hex(path: Path, chip: Chip) -> int:
    """Returns the number of bytes in an Intel HEX file; raises if it is damaged or outside the chip's flash."""
    try:
        text = path.read_text(encoding="ascii")
        records = [bytes.fromhex(line[1:]) for line in text.split()]
    except (OSError, ValueError) as exc:
        raise Stm8GenError(f"cannot read {path}: {exc}") from exc
    if (
        any(line[0] != ":" for line in text.split())
        or any(len(r) < 5 or len(r) != r[0] + 5 or sum(r) & 0xFF or r[3] not in (0, 1, 4) for r in records)
        or not records
        or records[-1][3] != 1
    ):
        raise Stm8GenError(f"{path}: not a complete Intel HEX file")
    addresses = hex_addresses(text)
    if not addresses:
        raise Stm8GenError(f"{path}: contains no data")
    if min(addresses) < FLASH_START or max(addresses) >= FLASH_START + chip.flash_bytes:
        raise Stm8GenError(f"{path}: does not fit the {chip.flash_bytes} bytes of flash in {chip.name}")
    return len(addresses)


def build(folder: Path, name: str, chip: Chip) -> BuildResult:
    """Compile every .c file in folder. A failed build never leaves a hex file behind."""
    sdcc = find_sdcc()
    folder = folder.resolve()
    out = folder / "build"
    hex_path = out / f"{name}.hex"
    sources = sorted(folder.glob("*.c"), key=lambda p: (p.name != "main.c", p.name))
    if not sources or sources[0].name != "main.c":
        raise Stm8GenError(f"no main.c in {folder}; generate the code first")
    out.mkdir(exist_ok=True)
    hex_path.unlink(missing_ok=True)

    def compile_one(source: Path) -> tuple[int, str]:
        return run([sdcc, *CFLAGS, "-c", source.name, "-o", f"build/{source.stem}.rel"], folder, 60)

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(compile_one, sources))
    output = "".join(text for _, text in results)
    ok = all(code == 0 for code, _ in results)
    if ok:
        objects = [f"build/{s.stem}.rel" for s in sources]
        code, text = run([sdcc, "-mstm8", "--out-fmt-ihx", "-o", f"build/{name}.hex", *objects], folder, 60)
        output += text
        ok = code == 0 and hex_path.is_file()

    result = BuildResult(ok, output, parse_output(output))
    if ok:
        addresses = hex_addresses(hex_path.read_text(encoding="ascii"))
        result.flash_used = len(addresses)
        # SDCC does not reliably reject programs that are too big, so check here
        end = FLASH_START + chip.flash_bytes
        if not addresses or min(addresses) < FLASH_START or max(addresses) >= end:
            result.ok = False
            result.diagnostics.append(
                Diagnostic("error", f"program does not fit: {len(addresses)} bytes, {chip.name} has {chip.flash_bytes}")
            )
    if result.ok:
        result.hex_path = hex_path
    else:
        hex_path.unlink(missing_ok=True)
        if not any(d.severity == "error" for d in result.diagnostics):
            result.diagnostics.append(Diagnostic("error", "SDCC failed; see the output"))
    return result
