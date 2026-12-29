import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox

    from stm8gen.gui import i18n, main_window, theme
    from stm8gen.gui.main_window import MainWindow
except ImportError as exc:
    raise unittest.SkipTest(f"PySide6 not installed: {exc}")

from stm8gen.core.errors import Stm8GenError
from stm8gen.core.project import load_project
from stm8gen.toolchain.sdcc import BuildResult, Diagnostic

EXAMPLE = Path(__file__).parents[1] / "examples" / "blink" / "blink.json"
app = QApplication.instance() or QApplication([])


def pick(combo, data):
    """Choose an entry the way a user does."""
    index = combo.findData(data)
    assert combo.model().item(index).isEnabled(), f"{data} is disabled"
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


class GuiTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        # not the settings of whoever runs the tests
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(self.dir / "settings"))
        QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "stm8gen", "stm8gen").setValue("language", "en")
        self.window = MainWindow()
        self.window.show()
        self.addCleanup(self.close)

    def close(self):
        self.window.setWindowModified(False)
        self.window.close()
        self.window.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def open_example(self):
        path = self.dir / "blink.json"
        shutil.copy(EXAMPLE, path)
        self.assertTrue(self.window.open_path(path))
        return path

    def click_pin(self, name):
        view = self.window.chip_view
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=QPointF(view.pin_rect(name).center()).toPoint())

    def problems(self):
        view = self.window.problems
        return "\n".join(view.item(i).text() for i in range(view.count()))

    def wait(self):
        deadline = time.monotonic() + 5
        while self.window.busy and time.monotonic() < deadline:
            QTest.qWait(5)
        self.assertFalse(self.window.busy)

    def test_opening_does_not_modify(self):
        path = self.open_example()
        self.assertFalse(self.window.isWindowModified())
        self.assertEqual(self.problems(), "")
        self.assertTrue(self.window.save())
        self.assertEqual(load_project(path), load_project(EXAMPLE))

    def test_configure_a_pin(self):
        self.click_pin("PC3")
        panel = self.window.pin_panel
        self.assertEqual(panel.pin, "PC3")
        pick(panel.mode, "output-pp")
        panel.label.setText("relay")
        panel.label.editingFinished.emit()
        pick(panel.initial, "high")
        pick(panel.speed, "fast")
        cfg = self.window.project.pins["PC3"]
        self.assertEqual((cfg.mode, cfg.label, cfg.initial, cfg.speed), ("output-pp", "RELAY", "high", "fast"))
        self.assertTrue(self.window.isWindowModified())
        self.assertIn("RELAY_TOGGLE", self.window.previews["board.h"].toPlainText())
        pick(panel.mode, None)
        self.assertEqual(self.window.project.pins, {})

    def test_impossible_modes_are_disabled(self):
        self.click_pin("PB5")
        mode = self.window.pin_panel.mode
        enabled = {mode.itemData(i) for i in range(mode.count()) if mode.model().item(i).isEnabled()}
        self.assertEqual(enabled, {None, "input-floating", "output-od"})

    def test_all_pins_are_clickable(self):
        for name in self.window.chip.pins:
            self.click_pin(name)
            self.assertEqual(self.window.pin_panel.pin, name)

    def test_conflict_is_shown_and_can_be_fixed(self):
        self.click_pin("PD5")
        pick(self.window.pin_panel.mode, "output-pp")
        self.window.peripheral_panel.uart.click()
        self.assertIn("pin PD5: already used by UART1_TX", self.problems())
        self.assertEqual(self.window.chip_view._states["PD5"].kind, "conflict")
        self.window.problems.itemActivated.emit(self.window.problems.item(0))
        pick(self.window.pin_panel.mode, None)
        self.assertEqual(self.problems(), "")
        self.assertEqual(self.window.chip_view._states["PD5"].kind, "peripheral")

    def test_clock(self):
        panel = self.window.clock_panel
        pick(panel.hsi_div, 8)
        self.assertEqual(panel.cpu.text(), "2 MHz")
        pick(panel.source, "hse-crystal")
        self.assertEqual((self.window.project.clock.hsi_div, self.window.project.clock.hse_hz), (1, 8_000_000))
        self.assertEqual(self.problems(), "")
        panel.hse.setValue(500_000)
        self.assertIn("hse_hz", self.problems())
        pick(panel.source, "hsi")
        self.assertIsNone(self.window.project.clock.hse_hz)
        self.assertEqual(self.problems(), "")

    def test_pwm(self):
        panel = self.window.peripheral_panel
        panel.pwm.click()
        self.assertEqual(self.window.project.pwm.channels, {"CH1": 50})
        self.assertEqual(self.window.chip_view._states["PD4"].text, "TIM2_CH1")
        panel.frequency.setValue(50)
        panel.channels["CH3"][0].click()
        panel.channels["CH3"][1].setValue(7.5)
        panel.channels["CH1"][0].click()
        self.assertEqual((self.window.project.pwm.frequency_hz, self.window.project.pwm.channels), (50, {"CH3": 7.5}))
        self.assertIn("pwm_ch3_set(3000U)", self.window.previews["board.c"].toPlainText())
        panel.channels["CH3"][0].click()
        self.assertIn("at least one channel", self.problems())
        panel.pwm.click()
        self.assertIsNone(self.window.project.pwm)
        self.assertEqual(self.problems(), "")

    def test_pin_interrupt(self):
        panel = self.window.pin_panel
        for pin, edge in (("PD2", "rising"), ("PD3", "falling")):
            self.click_pin(pin)
            pick(panel.mode, "input-pullup")
            self.assertTrue(panel.interrupt.isVisible())
            pick(panel.interrupt, edge)
        self.assertIn("pin PD3: interrupt edge", self.problems())
        pick(panel.interrupt, "rising")
        self.assertEqual(self.problems(), "")
        self.assertIn("portd_interrupt", self.window.previews["board.h"].toPlainText())
        pick(panel.mode, "output-pp")
        self.assertFalse(panel.interrupt.isVisible())
        self.assertIsNone(self.window.project.pins["PD3"].interrupt)

    def test_spi(self):
        panel = self.window.peripheral_panel
        panel.spi.click()
        pick(panel.spi_speed, 4_000_000)
        pick(panel.spi_mode, 3)
        spi = self.window.project.spi
        self.assertEqual((spi.max_hz, spi.mode), (4_000_000, 3))
        self.assertIn("MISO PC7. Runs at 4 MHz", panel.spi_info.text())
        spi.max_hz = 3_000_000  # as an edited file could have
        panel.load(self.window.project, self.window.chip)
        self.assertEqual(panel.spi_speed.currentData(), 3_000_000)
        self.assertIn("Runs at 2 MHz", panel.spi_info.text())
        panel.spi.click()
        self.assertIsNone(self.window.project.spi)

    def test_i2c(self):
        panel = self.window.peripheral_panel
        panel.i2c.click()
        self.assertEqual(self.window.project.i2c_hz, 100_000)
        pick(panel.i2c_speed, 400_000)
        self.assertEqual(self.window.project.i2c_hz, 400_000)
        self.assertIn("380.952 kHz", panel.i2c_info.text())
        self.assertEqual(self.window.chip_view._states["PB5"].kind, "peripheral")
        panel.i2c.click()
        self.assertIsNone(self.window.project.i2c_hz)

    def test_receive_buffer(self):
        panel = self.window.peripheral_panel
        self.assertFalse(panel.rx_buffer.isEnabled())
        panel.uart.click()
        self.assertEqual(self.window.project.uart1.rx_buffer, 32)
        pick(panel.rx_buffer, 64)
        self.assertEqual(self.window.project.uart1.rx_buffer, 64)
        self.assertIn("rx_data[64]", self.window.previews["board.c"].toPlainText())

    def test_adc_and_peripheral_conflict(self):
        panel = self.window.peripheral_panel
        self.assertEqual(list(panel.adc), ["AIN2", "AIN3", "AIN4", "AIN5", "AIN6"])
        panel.adc["AIN3"].click()
        self.assertEqual(self.window.project.adc, ["AIN3"])
        self.assertEqual(self.window.chip_view._states["PD2"].kind, "peripheral")
        panel.uart.click()
        panel.adc["AIN5"].click()
        self.assertIn("pin PD5: used by both UART1_TX and AIN5", self.problems())
        self.assertEqual(self.window.chip_view._states["PD5"].kind, "conflict")
        panel.adc["AIN5"].click()
        self.assertEqual(self.problems(), "")

    def test_save_takes_over_unfinished_typing(self):
        path = self.open_example()
        self.click_pin("PB5")
        self.window.pin_panel.label.setText("lamp")  # focus is still in the field
        self.assertTrue(self.window.save())
        self.assertEqual(load_project(path).pins["PB5"].label, "LAMP")

    def test_new_project_is_named_after_its_file(self):
        target = self.dir / "My board ü.json"
        with mock.patch.object(main_window.QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            self.window.start("generate")
        self.assertEqual(load_project(target).name, "My-board")
        self.assertTrue((self.dir / "board.c").is_file())

    def test_generate_reports_foreign_files(self):
        self.open_example()
        (self.dir / "main.c").write_text("int main;\n")
        self.window.start("generate")
        self.assertIn("no USER CODE blocks", self.problems())
        self.assertFalse((self.dir / "board.c").exists())

    def test_cancel_keeps_the_project(self):
        self.open_example()
        self.window.setWindowModified(True)
        with mock.patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Cancel):
            self.window.new()
            self.assertFalse(self.window.close())
        self.assertIn("PB5", self.window.project.pins)

    def test_failed_build_is_not_flashed(self):
        self.open_example()
        failed = BuildResult(False, "text", [Diagnostic("error", "bad", "main.c", 3)])
        with mock.patch.object(main_window, "build", return_value=failed), \
             mock.patch.object(main_window, "flash") as flash:
            self.window.start("flash")
            self.assertFalse(self.window.close())  # not while busy
            self.wait()
        flash.assert_not_called()
        self.assertIn("main.c:3: error: bad", self.problems())
        self.assertTrue(self.window.build_action.isEnabled())

    def test_themes(self):
        for choice, expected in (("dark", theme.DARK), ("light", theme.LIGHT)):
            self.window.set_theme(choice)
            self.assertIs(theme.current, expected)
            self.assertEqual(app.palette().window().color().name(), expected.window)
        self.window.theme_button.click()
        self.assertIs(theme.current, theme.DARK)
        self.assertTrue(self.window.theme_actions["dark"].isChecked())
        again = MainWindow()
        self.addCleanup(again.close)
        self.assertEqual(again.theme_choice, "dark")  # remembered

    def test_changing_the_language_keeps_the_project(self):
        self.open_example()
        self.click_pin("PD5")
        pick(self.window.pin_panel.mode, "output-pp")
        self.window.peripheral_panel.uart.click()
        self.assertTrue(self.window.peripheral_panel.sections["UART1"].is_open())
        project = self.window.project
        for code in i18n.LANGUAGES:
            self.window.set_language(code)
            app.processEvents()
            self.assertIs(self.window.project, project)
            self.assertTrue(self.window.isWindowModified())
            self.assertEqual(self.window.pin_panel.pin, "PD5")
            self.assertTrue(self.window.peripheral_panel.sections["UART1"].is_open())
            self.assertIn("UART1_TX", self.problems())
            if code != "en":
                self.assertNotIn("already used", self.problems())
        self.window.set_language("tr")
        self.assertEqual(self.problems(), "hata: pin PD5: zaten kullanan var: UART1_TX")
        self.assertEqual(self.window.build_action.text(), "Derle")
        with mock.patch.object(self.window, "start") as start:  # the shortcuts of the old widgets are gone
            QTest.keyClick(self.window, Qt.Key.Key_F7)
        start.assert_called_once_with("build")

    def test_translated_messages(self):
        self.addCleanup(i18n.set_language, "en")
        i18n.set_language("de")
        self.assertEqual(i18n.tr_message("pin PD5: used by both UART1_TX and the HSE crystal"),
                         "Pin PD5: gleichzeitig benutzt von UART1_TX und HSE-Quarz")  # fmt: skip
        self.assertEqual(i18n.tr_message("Undefined identifier 'x'"), "Undefined identifier 'x'")
        i18n.set_language("no such language")
        self.assertEqual(i18n.tr("Save"), "Save")

    def test_one_section_is_open_at_a_time(self):
        sections = self.window.peripheral_panel.sections
        self.window.peripheral_panel.spi.click()
        self.window.peripheral_panel.i2c.click()
        self.assertEqual([name for name, section in sections.items() if section.is_open()], ["I2C"])
        self.window.peripheral_panel.i2c.click()  # turning it off leaves it open
        self.assertTrue(sections["I2C"].is_open())

    def test_pin_leads_to_its_peripherals(self):
        self.click_pin("PD5")
        shortcuts = self.window.pin_panel.shortcuts
        buttons = [w for i in range(shortcuts.count()) if (w := shortcuts.itemAt(i).widget())]
        self.assertEqual([b.text() for b in buttons], ["ADC", "UART1"])
        buttons[1].click()
        self.assertIs(self.window.settings.currentWidget().widget(), self.window.peripheral_panel)
        self.assertTrue(self.window.peripheral_panel.sections["UART1"].is_open())

    def test_flash(self):
        self.open_example()
        hex_path = self.dir / "x.hex"
        with mock.patch.object(main_window, "build", return_value=BuildResult(True, "", [], hex_path, 100)), \
             mock.patch.object(main_window, "flash", side_effect=["fine", Stm8GenError("the chip does not answer")]) as flash:
            self.window.start("flash")
            self.wait()
            self.assertIn("programmed and verified", self.window.statusBar().currentMessage())
            self.window.start("flash")
            self.wait()
        flash.assert_called_with(hex_path, self.window.chip)
        self.assertIn("does not answer", self.problems())


if __name__ == "__main__":
    unittest.main()
