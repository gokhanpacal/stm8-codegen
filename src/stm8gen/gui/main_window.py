from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from PySide6.QtCore import QLocale, QObject, QRunnable, Qt, QSettings, QSize, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QDesktopServices,
    QFontDatabase,
    QGuiApplication,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.chip import available_chips, load_chip
from ..core.errors import Stm8GenError
from ..core.generate import generate, write_files
from ..core.project import Project, load_project, save_project
from ..core.validate import pin_users
from ..core.vscode import vscode_files
from ..toolchain.sdcc import BuildResult, Diagnostic, build
from ..toolchain.stvp import flash
from . import theme
from .chip_view import ChipView, PinState
from .i18n import LANGUAGES, language, number, set_language, system_language, tr, tr_message
from .panels import ClockPanel, PeripheralPanel, PinPanel
from .widgets import CHighlighter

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


def _text(problem: Diagnostic) -> str:
    where = f"{problem.file}:{problem.line}: " if problem.file else ""
    return f"{where}{tr(problem.severity)}: {tr_message(problem.message)}"


class MainWindow(QMainWindow):
    THEMES = {"system": "Same as the system", "light": "Light", "dark": "Dark"}
    LEGEND = ("output", "input", "peripheral", "conflict", "unused")

    def __init__(self):
        super().__init__()
        self.path: Path | None = None
        self.busy = False
        self._job: _Job | None = None
        self.pool = QThreadPool(self)
        self.options = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "stm8gen", "stm8gen")
        choice = self.options.value("theme")
        self.theme_choice = choice if choice in theme.CHOICES else "system"
        set_language(self.options.value("language") or system_language())
        theme.apply(QApplication.instance(), self.theme_choice)
        self.project = Project(UNTITLED, available_chips()[0])
        self._build_ui()
        self.resize(1160, 820)
        self._set_project(self.project, None)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._system_theme_changed)

    # --- look and language ---

    def _build_ui(self) -> None:
        self.setLocale(QLocale())  # decimal separator of the number fields
        self.chip_view = ChipView()
        self.legend = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.pin_panel, self.clock_panel, self.peripheral_panel = PinPanel(), ClockPanel(), PeripheralPanel()
        self.panels = (self.pin_panel, self.clock_panel, self.peripheral_panel)
        self.settings = QTabWidget()
        for panel, title in zip(self.panels, (tr("Pin"), tr("Clock"), tr("Peripherals"))):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QScrollArea.Shape.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            area.setWidget(panel)
            self.settings.addTab(area, title)
            panel.changed.connect(self._changed)
        self.settings.setMinimumWidth(max(380, self.peripheral_panel.minimumSizeHint().width() + 24))

        self.problems = QListWidget()
        self.problems.setWordWrap(True)
        self.problems.itemActivated.connect(self._open_problem)
        fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.previews = {name: QPlainTextEdit(readOnly=True) for name in ("board.c", "board.h")}
        self.output = QPlainTextEdit(readOnly=True)
        for view in (*self.previews.values(), self.output):
            view.setFont(fixed)
            view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.highlighters = [CHighlighter(view.document()) for view in self.previews.values()]
        self.bottom = QTabWidget()
        self.bottom.addTab(self.problems, tr("Problems"))
        for name, view in self.previews.items():
            self.bottom.addTab(view, name)
        self.bottom.addTab(self.output, tr("Output"))
        for tabs in (self.settings, self.bottom):
            tabs.setDocumentMode(False)
            tabs.tabBar().setDrawBase(False)

        card = QFrame()
        card.setObjectName("card")
        inside = QVBoxLayout(card)
        inside.addWidget(self.chip_view, 1)
        inside.addWidget(self.legend)
        top = QSplitter(Qt.Orientation.Horizontal)
        top.addWidget(card)
        top.addWidget(self.settings)
        top.setStretchFactor(0, 1)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(top)
        split.addWidget(self.bottom)
        split.setStretchFactor(1, 1)
        split.setSizes([510, 230])
        for splitter in (top, split):
            splitter.setChildrenCollapsible(False)
            splitter.setHandleWidth(10)
        center = QWidget()
        outer = QVBoxLayout(center)
        outer.setContentsMargins(12, 2, 12, 4)
        outer.addWidget(split)
        self.setCentralWidget(center)

        self._make_actions()
        self.state_label = QLabel()
        self.statusBar().addPermanentWidget(self.state_label)
        self.chip_view.pin_selected.connect(self._pin_selected)
        self.pin_panel.peripheral_requested.connect(self._show_peripheral)
        self._show_theme()

    def _show_theme(self) -> None:
        """Everything that takes its colors from Python instead of the style sheet."""
        for action, name in self.icons.items():
            action.setIcon(theme.icon(name, "#ffffff" if action is self.flash_action else None))
        self.theme_button.setIcon(theme.icon("sun" if theme.current is theme.DARK else "moon"))
        self.language_button.setIcon(theme.icon("language"))
        self.theme_actions[self.theme_choice].setChecked(True)
        colors = theme.current.pins
        self.legend.setText("&nbsp;&nbsp;&nbsp;&nbsp; ".join(
            f'<span style="color:{colors[kind]}; font-size:17px">●</span>&nbsp;{tr(kind)}' for kind in self.LEGEND
        ))  # fmt: skip
        for highlighter in self.highlighters:
            highlighter.set_colors()
        self.chip_view.update()

    def set_theme(self, choice: str) -> None:
        self.theme_choice = choice
        self.options.setValue("theme", choice)
        theme.apply(QApplication.instance(), choice)
        self._show_theme()
        self._refresh()

    def toggle_theme(self) -> None:
        self.set_theme("light" if theme.current is theme.DARK else "dark")

    def _system_theme_changed(self) -> None:
        if self.theme_choice == "system":
            self.set_theme("system")

    def set_language(self, code: str) -> None:
        """Build the widgets again in the other language; the project and the view stay as they are."""
        self._commit_edits()
        self.options.setValue("language", code)
        set_language(code)
        output = self.output.toPlainText()
        pin, tab, bottom = self.pin_panel.pin, self.settings.currentIndex(), self.bottom.currentIndex()
        section = next((name for name, s in self.peripheral_panel.sections.items() if s.is_open()), None)
        problems = [self.problems.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.problems.count())]
        for action in self.actions_made:  # their shortcuts would clash with the new ones
            action.deleteLater()
        self.menuBar().clear()
        self.removeToolBar(self.toolbar)
        self.toolbar.deleteLater()
        self.statusBar().clearMessage()
        self.statusBar().removeWidget(self.state_label)
        self.state_label.deleteLater()
        self._build_ui()
        self.pin_panel.pin = self.chip_view.selected = pin
        self._refresh()
        self._show_problems(problems)
        self.output.setPlainText(output)
        if section:
            self.peripheral_panel.open_section(section)
        self.settings.setCurrentIndex(tab)
        self.bottom.setCurrentIndex(bottom)

    # --- actions ---

    def _make_actions(self) -> None:
        self.actions_made: list[QAction] = []
        self.icons: dict[QAction, str] = {}

        def action(text, slot, shortcut=None, tip=None, icon=None):
            item = QAction(text, self)
            item.triggered.connect(lambda _checked=False: slot())
            if shortcut:
                item.setShortcut(QKeySequence(shortcut))
            if tip:
                item.setToolTip(f"{tip} ({item.shortcut().toString()})" if shortcut else tip)
            if icon:
                self.icons[item] = icon
            self.actions_made.append(item)
            return item

        self.new_action = action(tr("New"), self.new, "Ctrl+N", tr("New project"), "new")
        self.open_action = action(tr("Open…"), self.open, "Ctrl+O", tr("Open a project"), "open")
        self.save_action = action(tr("Save"), self.save, "Ctrl+S", tr("Save the project"), "save")
        self.save_as_action = action(tr("Save As…"), self.save_as, "Ctrl+Shift+S")
        self.folder_action = action(
            tr("Open Folder"), self.open_folder, None, tr("Show the project folder"), "folder"
        )
        self.generate_action = action(
            tr("Generate"), lambda: self.start("generate"), "F5", tr("Save and write the C code"), "generate"
        )
        self.build_action = action(
            tr("Build"), lambda: self.start("build"), "F7", tr("Generate and compile with SDCC"), "build"
        )
        self.flash_action = action(
            tr("Flash"), lambda: self.start("flash"), "F8",
            tr("Build and program the chip, replacing its program"), "flash",
        )  # fmt: skip
        self.edit_actions = [self.new_action, self.open_action, self.save_action, self.save_as_action]
        self.run_actions = [self.generate_action, self.build_action, self.flash_action]

        menu = self.menuBar().addMenu(tr("&File"))
        menu.addActions([*self.edit_actions, self.folder_action])
        menu.addSeparator()
        menu.addAction(action(tr("Quit"), self.close, "Ctrl+Q"))
        self.menuBar().addMenu(tr("&Project")).addActions(self.run_actions)
        view = self.menuBar().addMenu(tr("&View"))

        def choices(title, items, slot):
            group, sub = QActionGroup(self), view.addMenu(title)
            made = {}
            for key, text in items.items():
                made[key] = action(text, lambda key=key: slot(key))
                made[key].setCheckable(True)
                group.addAction(made[key])
                sub.addAction(made[key])
            return sub, made

        _, self.theme_actions = choices(
            tr("Theme"), {key: tr(text) for key, text in self.THEMES.items()}, self.set_theme
        )
        # later, because the menu that is being used gets replaced
        self.language_menu, self.language_actions = choices(
            tr("Language"), LANGUAGES, lambda code: QTimer.singleShot(0, lambda: self.set_language(code))
        )
        self.language_actions[language()].setChecked(True)

        self.toolbar = bar = QToolBar()
        self.addToolBar(bar)
        bar.setMovable(False)
        bar.toggleViewAction().setEnabled(False)
        bar.setIconSize(QSize(18, 18))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        bar.addActions(self.edit_actions[:3])
        bar.addAction(self.folder_action)
        space = QWidget()
        space.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(space)
        self.theme_button, self.language_button = QToolButton(), QToolButton()
        self.theme_button.setToolTip(tr("Switch between light and dark"))
        self.theme_button.setAccessibleName(tr("Theme"))
        self.theme_button.clicked.connect(self.toggle_theme)
        self.language_button.setToolTip(tr("Change the language"))
        self.language_button.setText(language().upper())
        self.language_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.language_button.setAccessibleName(tr("Language"))
        self.language_button.setMenu(self.language_menu)
        self.language_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.language_button.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        bar.addWidget(self.theme_button)
        bar.addWidget(self.language_button)
        bar.addSeparator()
        bar.addActions(self.run_actions)
        bar.widgetForAction(self.flash_action).setObjectName("primary")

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
        box = QMessageBox(QMessageBox.Icon.Question, tr("Unsaved changes"), tr("Save the changes to this project?"),
                          buttons.Save | buttons.Discard | buttons.Cancel, self)  # fmt: skip
        for button, text in ((buttons.Save, "Save"), (buttons.Discard, "Don't Save"), (buttons.Cancel, "Cancel")):
            box.button(button).setText(tr(text))
        box.setDefaultButton(buttons.Save)
        answer = box.exec()
        return self.save() if answer == buttons.Save else answer == buttons.Discard

    def new(self) -> None:
        if self._may_discard():
            self._set_project(Project(UNTITLED, available_chips()[0]), None)

    def open(self) -> None:
        if self._may_discard():
            name, _ = QFileDialog.getOpenFileName(self, tr("Open project"), self._folder(), tr(FILE_FILTER))
            if name:
                self.open_path(Path(name))

    def open_path(self, path: Path) -> bool:
        try:
            project = load_project(path)
            load_chip(project.chip)
        except Stm8GenError as exc:
            QMessageBox.critical(self, tr("Cannot open project"), "\n".join(map(tr_message, exc.messages)))
            return False
        self._set_project(project, path.resolve())
        return True

    def save(self) -> bool:
        self._commit_edits()
        return self._save_to(self.path) if self.path else self.save_as()

    def save_as(self) -> bool:
        self._commit_edits()
        name, _ = QFileDialog.getSaveFileName(self, tr("Save project"), self._folder(), tr(FILE_FILTER))
        return bool(name) and self._save_to(Path(name).with_suffix(".json").resolve())

    def _save_to(self, path: Path) -> bool:
        if self.project.name == UNTITLED:
            self.project.name = re.sub(r"[^A-Za-z0-9_-]+", "-", path.stem).strip("-") or "project"
        try:
            save_project(self.project, path)
        except Stm8GenError as exc:
            QMessageBox.critical(self, tr("Cannot save project"), "\n".join(map(tr_message, exc.messages)))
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

    def _show_peripheral(self, name: str) -> None:
        self.settings.setCurrentIndex(self.panels.index(self.peripheral_panel))
        self.peripheral_panel.open_section(name)

    def _pin_states(self, users: dict[str, list[str]]) -> dict[str, PinState]:
        states = {}
        for name, pin in self.chip.pins.items():
            cfg = self.project.pins.get(name)
            if pin.kind != "io":
                states[name] = PinState("power")
            elif name in users:
                names = [tr(user).split(" (")[0].removeprefix("the ") for user in users[name]] + ["GPIO"] * bool(cfg)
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
        self.pin_panel.reserved = {name: tr(" and ").join(map(tr, names)) for name, names in users.items()}
        for panel in self.panels:
            panel.load(self.project, self.chip)
        self.chip_view.set_chip(self.chip, self._pin_states(users))
        try:
            result = generate(self.project)
        except Stm8GenError as exc:
            self._show_problems([Diagnostic("error", m) for m in exc.messages])
            for view in self.previews.values():
                view.setPlainText(tr("Fix the problems to see the code."))
            return
        self._show_problems([Diagnostic("warning", m) for m in result.warnings])
        for file, view in self.previews.items():
            if view.toPlainText() != result.files[file]:
                view.setPlainText(result.files[file])

    def _show_problems(self, problems: list[Diagnostic]) -> None:
        self.problems.clear()
        for problem in problems:
            item = QListWidgetItem(_text(problem))
            item.setData(Qt.ItemDataRole.UserRole, problem)
            if problem.severity == "error":
                item.setForeground(QColor(theme.current.danger))
            self.problems.addItem(item)
        self.bottom.setTabText(0, tr("Problems ({})", len(problems)) if problems else tr("Problems"))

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
            self.statusBar().showMessage(tr("Nothing was generated"))
            return
        warnings = [Diagnostic("warning", m) for m in result.warnings]
        self._show_problems(warnings)
        self.output.setPlainText(tr("Generated: {}", ", ".join(written) or tr("already up to date")))
        if command == "generate":
            self.statusBar().showMessage(tr("Code written to {}", self.path.parent))
            return

        folder, name, chip = self.path.parent, self.project.name, self.chip
        self._run(tr("Building…"), lambda: build(folder, name, chip),
                  lambda built: self._built(built, warnings, command == "flash"))  # fmt: skip

    def _built(self, built: BuildResult, warnings: list[Diagnostic], then_flash: bool) -> None:
        self._show_problems(warnings + built.diagnostics)
        self.output.appendPlainText(built.output.strip())
        if not built.ok:
            self.bottom.setCurrentWidget(self.problems)
            self.statusBar().showMessage(tr("Build failed"))
            return
        chip = self.chip
        percent = number(f"{built.flash_used / chip.flash_bytes:.1%}")
        size = tr("{} of {} bytes ({})", built.flash_used, chip.flash_bytes, percent)
        self.output.appendPlainText(f"{tr('Built {}', built.hex_path)}\n{tr('Flash: {}', size)}")
        self.statusBar().showMessage(tr("Build finished: {}", size))
        if then_flash:
            self._run(tr("Programming the chip… do not unplug"), lambda: flash(built.hex_path, chip), self._flashed)

    def _flashed(self, output: str) -> None:
        self.output.appendPlainText(output.strip())
        self.statusBar().showMessage(tr("{} programmed and verified", self.chip.name))

    def _run(self, message: str, work, on_success) -> None:
        def finished(result, error):
            self._set_busy(False)
            if error:
                shown = [self.problems.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.problems.count())]
                self._show_problems(shown + [Diagnostic("error", text) for text in _messages(error)])
                self.bottom.setCurrentWidget(self.problems)
                self.statusBar().showMessage(tr("Failed"))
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
        for item in (*self.edit_actions, *self.run_actions, *self.language_actions.values()):
            item.setEnabled(not busy)
        self.settings.setEnabled(not busy)

    def closeEvent(self, event) -> None:
        if self.busy:
            self.statusBar().showMessage(tr("Wait until the current step is finished"))
            event.ignore()
        elif self._may_discard():
            event.accept()
        else:
            event.ignore()
