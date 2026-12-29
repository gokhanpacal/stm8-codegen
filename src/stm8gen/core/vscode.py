"""VS Code settings for a generated project: build and flash tasks, and IntelliSense for SDCC."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .generate import GENERATED_MARK

HEADER = f"// {GENERATED_MARK}. To keep your own changes, delete this line.\n"

# The same lines the command line prints: "main.c:12: error: text"
PROBLEM_MATCHER = {
    "owner": "stm8gen",
    "fileLocation": ["autoDetect", "${workspaceFolder}"],
    "pattern": {
        "regexp": r"^(.+?):(\d+): (error|warning): (.*)$",
        "file": 1,
        "line": 2,
        "severity": 3,
        "message": 4,
    },
}

# IntelliSense does not know SDCC, so its extensions to C are defined away
SDCC_DEFINES = [
    "__SDCC",
    "__SDCC_stm8",
    "__interrupt(irq)=",
    "__asm__(code)=",
    "__critical=",
    "__naked=",
    "__reentrant=",
    "__preserves_regs(...)=",
    "__code=const",
    "__data=",
    "__xdata=",
    "__pdata=",
]

# VS Code picks the configuration named after the system it runs on
SDCC_INCLUDES = {
    "Win32": ("windows-gcc-x86", ["${env:ProgramFiles}/SDCC/include"]),
    "Linux": ("linux-gcc-x86", ["/usr/share/sdcc/include"]),
    "Mac": ("macos-gcc-x86", ["/opt/homebrew/share/sdcc/include"]),
}


def _task(command: str, args: list[str], group) -> dict:
    return {
        "label": f"stm8gen: {command}",
        "type": "process",
        "command": "stm8gen",
        "args": [command, *args],
        "options": {"cwd": "${workspaceFolder}"},
        "group": group,
        "presentation": {"clear": True},
        "problemMatcher": PROBLEM_MATCHER,
    }


def vscode_files(project_file: Path, out_dir: Path) -> dict[str, str]:
    try:
        project = Path(os.path.relpath(project_file, out_dir)).as_posix()
    except ValueError:  # on another Windows drive
        project = project_file.resolve().as_posix()
    args = [project] if "/" not in project else [project, "-o", "."]
    tasks = {
        "version": "2.0.0",
        "tasks": [
            _task("build", args, {"kind": "build", "isDefault": True}),
            _task("flash", args, "build"),
        ],
    }
    cpp = {
        "version": 4,
        "configurations": [
            {
                "name": name,
                "compilerPath": "",
                "intelliSenseMode": mode,
                "cStandard": "c99",
                "includePath": ["${workspaceFolder}", *includes],
                "defines": SDCC_DEFINES,
            }
            for name, (mode, includes) in SDCC_INCLUDES.items()
        ],
    }
    return {
        f".vscode/{name}": HEADER + json.dumps(data, indent=2) + "\n"
        for name, data in (("tasks.json", tasks), ("c_cpp_properties.json", cpp))
    }
