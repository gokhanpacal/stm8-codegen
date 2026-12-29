from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFontDatabase, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QSplitter,
    QTabWidget,
)

from ..core.chip import available_chips, load_chip
from ..core.errors import Stm8GenError
from ..core.generate import generate, write_files
from ..core.project import Project, load_project, save_project
from ..core.validate import pin_users
from ..core.vscode import vscode_files
from ..toolchain.sdcc import BuildResult, Diagnostic, build
from ..toolchain.stvp import flash
from .chip_view import COLORS, ChipView, PinState
from .panels import ClockPanel, PeripheralPanel, PinPanel

UNTITLED = "untitled"
FILE_FILTER = "stm8gen project (*.json)"


class _Signals(QObject):
    done = Signal(object, object)  # result, error


class _Job(QRunnable):
    """Runs a function off the UI thread."""

    def __init__(self, work):
        super().__init__()
        self.work = work
        self.signals = _Signals()

    def run(self) -> None:
        try:
            result, error = self.work(), None
        except Exception as exc:  # shown to the user, whatever it is
            result, error = None, exc
        self.signals.done.emit(result, error)


def _messages(error: Exception) -> list[str]:
    return error.messages if isinstance(error, Stm8GenError) else [f"{type(error).__name__}: {error}"]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.path: Path | None = None
        self.busy = False
        self._job: _Job | None = None
        self.pool = QThreadPool(self)

        self.chip_view = ChipView()
        self.pin_panel, self.clock_panel, self.peripheral_panel = PinPanel(), ClockPanel(), PeripheralPanel()
        self.panels = (self.pin_panel, self.clock_panel, self.peripheral_panel)
        self.settings = QTabWidget()
        for panel, title in zip(self.panels, ("Pin", "Clock", "Peripherals")):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QScrollArea.Shape.NoFrame)
            area.setWidget(panel)
            self.settings.addTab(area, title)
            panel.changed.connect(self._changed)
        self.settings.setMinimumWidth(300)

        self.problems = QListWidget()
        self.problems.itemActivated.connect(self._open_problem)
        fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.previews = {name: QPlainTextEdit(readOnly=True) for name in ("board.c", "board.h")}
        self.output = QPlainTextEdit(readOnly=True)
        for view in (*self.previews.values(), self.output):
            view.setFont(fixed)
            view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.bottom = QTabWidget()
        self.bottom.addTab(self.problems, "Problems")
        for name, view in self.previews.items():
            self.bottom.addTab(view, name)
        self.bottom.addTab(self.output, "Output")

        top = QSplitter(Qt.Orientation.Horizontal)
        top.addWidget(self.chip_view)
        top.addWidget(self.settings)
        top.setStretchFactor(0, 1)
        top.setChildrenCollapsible(False)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(top)
        split.addWidget(self.bottom)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        self.setCentralWidget(split)
        self.resize(1000, 760)

        self._make_actions()
        self.state_label = QLabel()
        self.statusBar().addPermanentWidget(self.state_label)
        self.chip_view.pin_selected.connect(self._pin_selected)
        self._set_project(Project(UNTITLED, available_chips()[0]), None)

    # --- actions ---

    def _make_actions(self) -> None:
        def action(text, slot, shortcut=None, tip=None):
            item = QAction(text, self)
            item.triggered.connect(lambda _checked=False: slot())
            if shortcut:
                item.setShortcut(QKeySequence(shortcut))
            if tip:
                item.setToolTip(f"{tip} ({item.shortcut().toString()})" if shortcut else tip)
            return item

        self.new_action = action("New", self.new, "Ctrl+N", "New project")
        self.open_action = action("Open…", self.open, "Ctrl+O", "Open a project")
        self.save_action = action("Save", self.save, "Ctrl+S", "Save the project")
        self.save_as_action = action("Save As…", self.save_as, "Ctrl+Shift+S")
        self.folder_action = action("Open Folder", self.open_folder, None, "Show the project folder")
        self.generate_action = action("Generate", lambda: self.start("generate"), "F5", "Save and write the C code")
        self.build_action = action("Build", lambda: self.start("build"), "F7", "Generate and compile with SDCC")
        self.flash_action = action(
            "Flash", lambda: self.start("flash"), "F8", "Build and program the chip, replacing its program"
        )
        self.edit_actions = [self.new_action, self.open_action, self.save_action, self.save_as_action]
        self.run_actions = [self.generate_action, self.build_action, self.flash_action]

        menu = self.menuBar().addMenu("&File")
        menu.addActions([*self.edit_actions, self.folder_action])
        menu.addSeparator()
        menu.addAction(action("Quit", self.close, "Ctrl+Q"))
        self.menuBar().addMenu("&Project").addActions(self.run_actions)
        bar = self.addToolBar("Main")
        bar.setMovable(False)
        bar.addActions(self.edit_actions[:3])
        bar.addSeparator()
        bar.addActions(self.run_actions)
        bar.addSeparator()
        bar.addAction(self.folder_action)

    def _commit_edits(self) -> None:
        """Shortcuts do not move focus, so a half-typed field has to be taken over first."""
        self.pin_panel._label_edited()
        self.peripheral_panel._baud_typed()
        self.clock_panel.hse.interpretText()
        self.peripheral_panel.frequency.interpretText()
        for _, duty in self.peripheral_panel.channels.values():
            duty.interpretText()

    def _may_discard(self) -> bool:
        self._commit_edits()
        if not self.isWindowModified():
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self, "Unsaved changes", "Save the changes to this project?",
            buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save,
        )  # fmt: skip
        return self.save() if answer == buttons.Save else answer == buttons.Discard

    def new(self) -> None:
        if self._may_discard():
            self._set_project(Project(UNTITLED, available_chips()[0]), None)

    def open(self) -> None:
        if self._may_discard():
            name, _ = QFileDialog.getOpenFileName(self, "Open project", self._folder(), FILE_FILTER)
            if name:
                self.open_path(Path(name))

    def open_path(self, path: Path) -> bool:
        try:
            project = load_project(path)
            load_chip(project.chip)
        except Stm8GenError as exc:
            QMessageBox.critical(self, "Cannot open project", "\n".join(exc.messages))
            return False
        self._set_project(project, path.resolve())
        return True

    def save(self) -> bool:
        self._commit_edits()
        return self._save_to(self.path) if self.path else self.save_as()

    def save_as(self) -> bool:
        self._commit_edits()
        name, _ = QFileDialog.getSaveFileName(self, "Save project", self._folder(), FILE_FILTER)
        return bool(name) and self._save_to(Path(name).with_suffix(".json").resolve())

    def _save_to(self, path: Path) -> bool:
        if self.project.name == UNTITLED:
            self.project.name = re.sub(r"[^A-Za-z0-9_-]+", "-", path.stem).strip("-") or "project"
        try:
            save_project(self.project, path)
        except Stm8GenError as exc:
            QMessageBox.critical(self, "Cannot save project", "\n".join(exc.messages))
            return False
        self.path = path
        self.setWindowModified(False)
        self._refresh()
        return True

    def _folder(self) -> str:
        return str(self.path.parent) if self.path else ""

    def open_folder(self) -> None:
        if self.path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._folder()))

    # --- project state ---

    def _set_project(self, project: Project, path: Path | None) -> None:
        self.project, self.path = project, path
        self.chip = load_chip(project.chip)
        self.output.clear()
        self.setWindowModified(False)
        self.pin_panel.pin = self.chip_view.selected = None
        self._refresh()

    def _changed(self) -> None:
        self.setWindowModified(True)
        self._refresh()

    def _pin_selected(self, name: str) -> None:
        self.pin_panel.show_pin(name)
        self.settings.setCurrentIndex(0)

    def _pin_states(self, users: dict[str, list[str]]) -> dict[str, PinState]:
        states = {}
        for name, pin in self.chip.pins.items():
            cfg = self.project.pins.get(name)
            if pin.kind != "io":
                states[name] = PinState("power")
            elif name in users:
                names = [user.split(" (")[0].removeprefix("the ") for user in users[name]] + ["GPIO"] * bool(cfg)
                states[name] = PinState("conflict" if len(names) > 1 else "peripheral", " + ".join(names))
            elif cfg:
                states[name] = PinState("output" if cfg.is_output else "input", cfg.label or cfg.mode)
        return states

    def _refresh(self) -> None:
        name = self.path.name if self.path else UNTITLED
        self.setWindowTitle(f"{name}[*] - stm8gen")
        self.state_label.setText(self.chip.name)
        self.folder_action.setEnabled(self.path is not None)

        users = pin_users(self.project, self.chip)
        self.pin_panel.reserved = {name: " and ".join(names) for name, names in users.items()}
        for panel in self.panels:
            panel.load(self.project, self.chip)
        self.chip_view.set_chip(self.chip, self._pin_states(users))
        try:
            result = generate(self.project)
        except Stm8GenError as exc:
            self._show_problems([Diagnostic("error", m) for m in exc.messages])
            for view in self.previews.values():
                view.setPlainText("Fix the problems to see the code.")
            return
        self._show_problems([Diagnostic("warning", m) for m in result.warnings])
        for file, view in self.previews.items():
            if view.toPlainText() != result.files[file]:
                view.setPlainText(result.files[file])

    def _show_problems(self, problems: list[Diagnostic]) -> None:
        self.problems.clear()
        for problem in problems:
            item = QListWidgetItem(str(problem))
            item.setData(Qt.ItemDataRole.UserRole, problem)
            if problem.severity == "error":
                item.setForeground(QColor(COLORS["conflict"]))
            self.problems.addItem(item)
        self.bottom.setTabText(0, f"Problems ({len(problems)})" if problems else "Problems")

    def _open_problem(self, item: QListWidgetItem) -> None:
        problem: Diagnostic = item.data(Qt.ItemDataRole.UserRole)
        pin = re.match(r"pin (\w+):", problem.message)
        if pin and pin[1] in self.chip.pins:
            self.chip_view.select(pin[1])
        elif problem.file and self.path:
            source = self.path.parent / problem.file
            code = shutil.which("code")
            if code and source.is_file():
                subprocess.Popen(
                    [code, "-g", f"{source}:{problem.line}"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
            elif source.is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(source)))

    # --- generate, build, flash ---

    def start(self, command: str) -> None:
        """Each command includes the steps before it."""
        if self.busy or not self.save():
            return
        try:
            result = generate(self.project)
            written = write_files(result.files | vscode_files(self.path, self.path.parent), self.path.parent)
        except (Stm8GenError, OSError) as exc:
            self._show_problems([Diagnostic("error", m) for m in _messages(exc)])
            self.bottom.setCurrentWidget(self.problems)
            self.statusBar().showMessage("Nothing was generated")
            return
        warnings = [Diagnostic("warning", m) for m in result.warnings]
        self._show_problems(warnings)
        self.output.setPlainText(f"Generated: {', '.join(written) or 'already up to date'}")
        if command == "generate":
            self.statusBar().showMessage(f"Code written to {self.path.parent}")
            return

        folder, name, chip = self.path.parent, self.project.name, self.chip
        self._run("Building…", lambda: build(folder, name, chip),
                  lambda built: self._built(built, warnings, command == "flash"))  # fmt: skip

    def _built(self, built: BuildResult, warnings: list[Diagnostic], then_flash: bool) -> None:
        self._show_problems(warnings + built.diagnostics)
        self.output.appendPlainText(built.output.strip())
        if not built.ok:
            self.bottom.setCurrentWidget(self.problems)
            self.statusBar().showMessage("Build failed")
            return
        chip = self.chip
        size = f"{built.flash_used} of {chip.flash_bytes} bytes ({built.flash_used / chip.flash_bytes:.1%})"
        self.output.appendPlainText(f"Built {built.hex_path}\nFlash: {size}")
        self.statusBar().showMessage(f"Build finished: {size}")
        if then_flash:
            self._run("Programming the chip… do not unplug", lambda: flash(built.hex_path, chip), self._flashed)

    def _flashed(self, output: str) -> None:
        self.output.appendPlainText(output.strip())
        self.statusBar().showMessage(f"{self.chip.name} programmed and verified")

    def _run(self, message: str, work, on_success) -> None:
        def finished(result, error):
            self._set_busy(False)
            if error:
                for text in _messages(error):
                    self.problems.addItem(QListWidgetItem(f"error: {text}"))
                    self.problems.item(self.problems.count() - 1).setData(
                        Qt.ItemDataRole.UserRole, Diagnostic("error", text)
                    )
                self.bottom.setTabText(0, f"Problems ({self.problems.count()})")
                self.bottom.setCurrentWidget(self.problems)
                self.statusBar().showMessage("Failed")
            else:
                on_success(result)

        self._set_busy(True)
        self.statusBar().showMessage(message)
        self._finished = finished
        self._job = _Job(work)
        self._job.setAutoDelete(False)
        # a bound method of this QObject, so Qt runs it on the UI thread
        self._job.signals.done.connect(self._job_done, Qt.ConnectionType.QueuedConnection)
        self.pool.start(self._job)

    def _job_done(self, result, error) -> None:
        self._finished(result, error)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        for item in (*self.edit_actions, *self.run_actions):
            item.setEnabled(not busy)
        self.settings.setEnabled(not busy)

    def closeEvent(self, event) -> None:
        if self.busy:
            self.statusBar().showMessage("Wait until the current step is finished")
            event.ignore()
        elif self._may_discard():
            event.accept()
        else:
            event.ignore()
