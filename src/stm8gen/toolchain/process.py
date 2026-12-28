from __future__ import annotations

import os
import subprocess
from pathlib import Path

from ..core.errors import Stm8GenError


def program_files(*parts: str) -> list[Path]:
    """The given path below each Windows 'Program Files' folder."""
    roots = [os.environ.get(name) for name in ("ProgramFiles", "ProgramFiles(x86)")]
    return [Path(root, *parts) for root in roots if root]


def run(command: list[str], cwd: Path, timeout: float) -> tuple[int, str]:
    """Run a tool without opening a console window; return exit code and combined output."""
    # SDCC only finds its own preprocessor when its folder is on PATH
    env = dict(os.environ, PATH=os.pathsep.join([str(Path(command[0]).parent), os.environ.get("PATH", "")]))
    try:
        done = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise Stm8GenError(f"{Path(command[0]).name} did not finish within {timeout:.0f} s") from exc
    except OSError as exc:
        raise Stm8GenError(f"cannot run {command[0]}: {exc}") from exc
    return done.returncode, done.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
