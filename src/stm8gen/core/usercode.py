"""Keeps USER CODE blocks when a file is regenerated."""

from __future__ import annotations

import re

from .errors import Stm8GenError

_MARKER = re.compile(r"^[ \t]*/\* USER CODE (BEGIN|END) (\w+) \*/[ \t]*$")


def extract_blocks(text: str, filename: str) -> dict[str, str]:
    blocks: dict[str, str] = {}
    current: str | None = None
    body: list[str] = []
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        match = _MARKER.match(line.rstrip("\r\n"))
        if not match:
            if current is not None:
                body.append(line)
            continue
        kind, name = match.groups()
        if kind == "BEGIN" and current is None and name not in blocks:
            current, body = name, []
        elif kind == "END" and current == name:
            blocks[name] = "".join(body)
            current = None
        else:
            raise Stm8GenError(f"{filename}:{number}: unexpected USER CODE {kind} {name}")
    if current is not None:
        raise Stm8GenError(f"{filename}: USER CODE BEGIN {current} has no matching END")
    return blocks


def merge(new_text: str, old_text: str, filename: str) -> str:
    """Return new_text with the block contents of old_text."""
    old = extract_blocks(old_text, filename)
    if not old:
        raise Stm8GenError(f"{filename}: exists but has no USER CODE blocks; move or rename it first")
    lost = sorted(n for n in old.keys() - extract_blocks(new_text, filename).keys() if old[n].strip())
    if lost:
        raise Stm8GenError(f"{filename}: USER CODE block {', '.join(lost)} no longer exists")

    out: list[str] = []
    skipping = False
    for line in new_text.splitlines(keepends=True):
        match = _MARKER.match(line.rstrip("\r\n"))
        if match and match[1] == "END":
            skipping = False
        if not skipping:
            out.append(line)
        if match and match[1] == "BEGIN" and match[2] in old:
            out.append(old[match[2]])
            skipping = True
    return "".join(out)
