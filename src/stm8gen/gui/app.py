from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from .main_window import MainWindow


def run(project: Path | None = None) -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("stm8gen")
    window = MainWindow()
    window.show()
    if project:
        window.open_path(project)
    return app.exec()


def main() -> int:
    """Entry point of stm8gen-gui: an optional project file as the only argument."""
    return run(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
