"""Command line: stm8gen check | generate | build | flash | gui | chips"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core.chip import available_chips, load_chip
from .core.errors import Stm8GenError
from .core.generate import generate, write_files
from .core.project import load_project
from .core.vscode import vscode_files
from .toolchain.sdcc import build, check_hex
from .toolchain.stvp import flash


def run_project_command(command: str, project_file: Path, out: Path) -> int:
    """generate, build and flash each include the steps before them."""
    project = load_project(project_file)
    result = generate(project)
    written = write_files(result.files | vscode_files(project_file, out), out)
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(f"{out}: {', '.join(written) if written else 'already up to date'}")
    if command == "generate":
        return 0

    chip = load_chip(project.chip)
    built = build(out, project.name, chip)
    for diagnostic in built.diagnostics:
        print(diagnostic, file=sys.stderr)
    if not built.ok:
        return 1
    print(f"{built.hex_path}: {built.flash_used} of {chip.flash_bytes} bytes")
    if command == "flash":
        flash(built.hex_path, chip)
        print(f"{chip.name}: programmed and verified")
    return 0


def flash_hex(hex_path: Path, chip_name: str | None) -> int:
    """Program a file that is already built, from any toolchain."""
    if not chip_name:
        raise Stm8GenError("a HEX file does not name its chip; add --chip, for example --chip STM8S103F3P6")
    chip = load_chip(chip_name)
    print(f"{hex_path}: {check_hex(hex_path, chip)} of {chip.flash_bytes} bytes")
    flash(hex_path, chip)
    print(f"{chip.name}: programmed and verified")
    return 0


def check_project(project_file: Path) -> int:
    """Apply every rule that generate applies, without writing files."""
    for warning in generate(load_project(project_file)).warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(f"{project_file}: ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="stm8gen", description="Code generator for STM8S")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check a project file without writing anything")
    check.add_argument("project", type=Path)
    for name, text in [
        ("generate", "generate C code from a project file"),
        ("build", "generate, then compile with SDCC"),
        ("flash", "generate, compile, then program the chip over ST-Link"),
    ]:
        sub = commands.add_parser(name, help=text)
        sub.add_argument("project", type=Path)
        sub.add_argument("-o", "--out", type=Path, help="output folder (default: next to the project file)")
        if name == "flash":
            sub.add_argument("--chip", help="program an existing .hex or .ihx file into this chip, without a project")
    gui = commands.add_parser("gui", help="open the graphical editor")
    gui.add_argument("project", type=Path, nargs="?")
    commands.add_parser("chips", help="list supported chips")
    args = parser.parse_args(argv)

    if args.command == "chips":
        print("\n".join(available_chips()))
        return 0
    if args.command == "gui":
        try:
            from .gui.app import run
        except ImportError as exc:
            if not (exc.name or "").startswith("PySide6"):
                raise
            print("error: the editor needs PySide6: pip install stm8gen[gui]", file=sys.stderr)
            return 1
        return run(args.project)
    try:
        if args.command == "flash" and args.project.suffix.lower() in (".hex", ".ihx"):
            return flash_hex(args.project, args.chip)
        if args.command == "check":
            return check_project(args.project)
        return run_project_command(args.command, args.project, args.out or args.project.parent)
    except Stm8GenError as exc:
        for message in exc.messages:
            print(f"error: {message}", file=sys.stderr)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
    return 1
