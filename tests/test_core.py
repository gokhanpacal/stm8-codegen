import contextlib
import itertools
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from stm8gen.cli import main
from stm8gen.core.chip import load_chip
from stm8gen.core.clock import compute_clock
from stm8gen.core.errors import Stm8GenError
from stm8gen.core.generate import generate, port_interrupts, port_setups, write_files
from stm8gen.core.peripherals import compute_adc_clock, compute_baud, compute_i2c, compute_pwm, compute_spi, compute_tick
from stm8gen.core.project import load_project, parse_project, project_to_dict
from stm8gen.core.vscode import PROBLEM_MATCHER, vscode_files
from stm8gen.toolchain.sdcc import Diagnostic

CHIP = load_chip("STM8S103F3P6")


def project(pins=None, peripherals=None, **clock):
    return parse_project(
        {"schema": 1, "name": "t", "chip": "STM8S103F3P6", "clock": clock,
         "pins": pins or {}, "peripherals": peripherals or {}}
    )


TICK = {"TIM4": {"mode": "tick-1ms"}}
UART = {"UART1": {"baud": 115200}}

ADC = {"ADC1": {"channels": ["AIN3", "AIN2"]}}


def pwm(frequency_hz=1000, **duties):
    channels = {name: {"duty": duty} for name, duty in duties.items()}
    return {"TIM2": {"mode": "pwm", "frequency_hz": frequency_hz, "channels": channels}}


# Covers every clock source and every pin mode
CONFIGS = {
    "empty": project(),
    "hsi": project(
        {
            "PB5": {"label": "LED", "mode": "output-od", "initial": "high"},
            "PD3": {"label": "BUTTON", "mode": "input-pullup"},
            "PC3": {"label": "OUT", "mode": "output-pp", "speed": "fast"},
            "PA3": {"mode": "input-floating"},
        }
    ),
    "tick": project(peripherals=TICK),
    "uart": project(peripherals=UART),
    "uart-polled": project(peripherals={"UART1": {"baud": 9600, "rx_buffer": 0}}),
    "uart-128": project(peripherals={"UART1": {"baud": 9600, "rx_buffer": 128}}),
    "tick+uart": project({"PB5": {"label": "LED", "mode": "output-od"}}, {**TICK, **UART}),
    "pwm": project(peripherals=pwm(CH2=50)),
    "pwm-slow": project(peripherals=pwm(1, CH3=7.5)),
    "adc": project(peripherals=ADC),
    "adc-slow": project(peripherals=ADC, hsi_div=8, cpu_div=128),
    "everything": project(
        {"PB5": {"label": "LED", "mode": "output-od"}},
        {**TICK, **UART, **ADC, **pwm(20_000, CH1=0, CH2=33.3, CH3=100)},
    ),
    "interrupts": project(
        {
            "PA1": {"mode": "input-pullup", "interrupt": "falling"},
            "PB4": {"mode": "input-floating", "interrupt": "both"},
            "PC4": {"mode": "input-pullup", "interrupt": "rising"},
            "PD2": {"mode": "input-pullup", "interrupt": "falling"},
            "PD3": {"label": "BUTTON", "mode": "input-pullup", "interrupt": "falling"},
        }
    ),
    "interrupt+tick": project({"PD3": {"mode": "input-pullup", "interrupt": "falling"}}, TICK),
    "i2c": project(peripherals={"I2C": {"speed_hz": 100_000}}),
    "i2c-fast": project({"PC3": {"label": "LED", "mode": "output-pp"}},
                        {"I2C": {"speed_hz": 400_000}, **TICK, **UART, **ADC, **pwm(CH1=5)}),
    "i2c-slow": project(peripherals={"I2C": {"speed_hz": 100_000}}, hsi_div=8, cpu_div=128),
    "spi": project({"PA3": {"label": "CS", "mode": "output-pp", "initial": "high"}}, {"SPI": {"max_hz": 1_000_000}}),
    "spi-mode-3": project(peripherals={"SPI": {"max_hz": 8_000_000, "mode": 3}, "I2C": {"speed_hz": 100_000}, **UART}),
    "spi-mode-2": project(peripherals={"SPI": {"max_hz": 62_500, "mode": 2}}),
    "crystal": project(source="hse-crystal", hse_hz=8_000_000, cpu_div=2),
    "external": project(source="hse-external", hse_hz=16_000_000),
}


class TempDirCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)


class ChipTest(unittest.TestCase):
    def test_tssop20_is_complete(self):
        self.assertEqual(sorted(p.number for p in CHIP.pins.values()), list(range(1, 21)))
        self.assertEqual(sum(p.kind == "io" for p in CHIP.pins.values()), 16)

    def test_register_addresses(self):
        # spot checks against DS6120 Rev 15
        for name, address in {"PA_ODR": 0x5000, "PB_ODR": 0x5005, "PC_CR1": 0x500D,
                              "PD_CR2": 0x5013, "CLK_CKDIVR": 0x50C6}.items():
            self.assertEqual(CHIP.registers[name], address)


class ClockTest(unittest.TestCase):
    def test_values(self):
        for cfg, expected in [
            (dict(), (16_000_000, 16_000_000, 0x00)),
            (dict(hsi_div=8), (2_000_000, 2_000_000, 0x18)),  # the reset value
            (dict(hsi_div=2, cpu_div=128), (8_000_000, 62_500, 0x0F)),
            (dict(source="hse-crystal", hse_hz=8_000_000, cpu_div=2), (8_000_000, 4_000_000, 0x01)),
        ]:
            with self.subTest(cfg):
                tree = compute_clock(CHIP, project(**cfg).clock)
                self.assertEqual((tree.f_master, tree.f_cpu, tree.ckdivr), expected)


class ValidationTest(unittest.TestCase):
    def assertRejected(self, text, make):
        with self.assertRaises(Stm8GenError) as caught:
            generate(make())
        self.assertIn(text, str(caught.exception))

    def test_pin_rules(self):
        for text, pins in [
            ("true open-drain", {"PB5": {"mode": "output-pp"}}),
            ("no internal pull-up", {"PB4": {"mode": "input-pullup"}}),
            ("fast output", {"PA1": {"mode": "output-pp", "speed": "fast"}}),
            ("SWIM", {"PD1": {"mode": "output-pp"}}),
            ("not an I/O pin", {"PC0": {"mode": "output-pp"}}),
            ("not an I/O pin", {"VDD": {"mode": "output-pp"}}),
            ("already used by PA3", {"PA3": {"mode": "input-floating", "label": "X"},
                                     "PC3": {"mode": "input-floating", "label": "X"}}),
            ("only applies to outputs", {"PA3": {"mode": "input-floating", "initial": "high"}}),
            ("only applies to inputs", {"PA3": {"mode": "output-pp", "interrupt": "falling"}}),
            ("must be one of", {"PA3": {"mode": "input-floating", "interrupt": "low"}}),
            ("all pins of port D share", {"PD2": {"mode": "input-pullup", "interrupt": "rising"},
                                          "PD3": {"mode": "input-pullup", "interrupt": "falling"}}),
            ("must look like", {"PA3": {"mode": "input-floating", "label": "led"}}),
            ("must be one of", {"PA3": {"mode": "output"}}),
            ("unknown key", {"PA3": {"mode": "input-floating", "pull": 1}}),
        ]:
            with self.subTest(text, pins=pins):
                self.assertRejected(text, lambda: project(pins))

    def test_clock_rules(self):
        for text, cfg in [
            ("required", dict(source="hse-crystal")),
            ("between", dict(source="hse-crystal", hse_hz=20_000_000)),
            ("no effect", dict(hse_hz=8_000_000)),
            ("only applies", dict(source="hse-crystal", hse_hz=8_000_000, hsi_div=2)),
            ("must be one of", dict(hsi_div=3)),
            ("must be one of", dict(cpu_div=True)),
        ]:
            with self.subTest(text, cfg=cfg):
                self.assertRejected(text, lambda: project(**cfg))

    def test_hse_claims_its_pins(self):
        pins = {"PA2": {"mode": "output-pp"}}
        self.assertRejected("crystal", lambda: project(pins, source="hse-crystal", hse_hz=8_000_000))
        result = generate(project(pins, source="hse-external", hse_hz=8_000_000))
        self.assertIn("EXTCLK", result.warnings[0])


class PeripheralTest(unittest.TestCase):
    def test_tick(self):
        for f_master, expected in [
            (16_000_000, (6, 249)), (8_000_000, (5, 249)), (2_000_000, (3, 249)), (1_000_000, (2, 249)),
        ]:
            tick = compute_tick(f_master)
            self.assertEqual((tick.pscr, tick.arr, tick.error), (*expected, 0))
        self.assertAlmostEqual(compute_tick(11_059_200).error, 0, delta=0.005)
        self.assertIsNone(compute_tick(1000))

    def test_baud(self):
        # 16 MHz: 9600 -> 1667 = 0x683, 115200 -> 139 = 0x8B
        for baud, brr1, brr2 in [(9600, 0x68, 0x03), (115200, 0x08, 0x0B)]:
            got = compute_baud(16_000_000, baud)
            self.assertEqual((got.brr1, got.brr2), (brr1, brr2))
        # div 0xD055 uses all four nibbles
        got = compute_baud(16_000_000, 300)
        self.assertEqual((got.brr1, got.brr2), (0x05, 0xD5))
        self.assertIsNone(compute_baud(16_000_000, 2_000_000))
        self.assertIsNone(compute_baud(16_000_000, 100))

    def test_pwm(self):
        for f_master, hz, expected in [
            (16_000_000, 1000, (0, 16000)),
            (16_000_000, 244, (1, 32787)),  # 65574 counts would not fit without the prescaler
            (16_000_000, 50, (3, 40000)),
            (16_000_000, 1, (8, 62500)),
            (125_000, 1000, (0, 125)),
        ]:
            got = compute_pwm(f_master, hz)
            self.assertEqual((got.pscr, got.counts), expected)
            self.assertAlmostEqual(got.frequency / hz, 1, delta=0.01)
        got = compute_pwm(16_000_000, 1000)
        self.assertEqual([got.compare(d) for d in (0, 7.5, 50, 100)], [0, 1200, 8000, 16000])
        self.assertIsNone(compute_pwm(16_000_000, 5_000_000))

    def test_pwm_code(self):
        code = generate(CONFIGS["everything"]).files["board.c"]
        for text in ("TIM2_ARRH = 0x03", "TIM2_ARRL = 0x1F", "TIM2_CCER1 = 0x11", "TIM2_CCER2 = 0x01",
                     "pwm_ch1_set(0U)", "pwm_ch2_set(266U)", "pwm_ch3_set(800U)"):
            self.assertIn(text, code)
        self.assertNotIn("CCER2", generate(CONFIGS["pwm"]).files["board.c"])

    def test_few_pwm_steps_warn(self):
        self.assertIn("only 80 duty steps", generate(project(peripherals=pwm(200_000, CH1=50))).warnings[0])

    def test_spi(self):
        for f_master, max_hz, expected in [
            (16_000_000, 8_000_000, (0, 8e6)), (16_000_000, 1_000_000, (3, 1e6)), (16_000_000, 999_999, (4, 5e5)),
            (16_000_000, 62_500, (7, 62_500)), (2_000_000, 8_000_000, (0, 1e6)),
        ]:
            got = compute_spi(f_master, max_hz)
            self.assertEqual((got.br, got.hz), expected)
        self.assertIsNone(compute_spi(16_000_000, 62_499))
        self.assertIn("SPI_CR1 = 0x5C;", generate(CONFIGS["spi"]).files["board.c"])  # SPE, /16, MSTR
        self.assertIn("SPI_CR1 = 0x47;", generate(CONFIGS["spi-mode-3"]).files["board.c"])  # SPE, /2, MSTR, CPOL, CPHA
        # RXNE comes half a clock early in modes 0 and 2, and BSY is already clear by then
        for mode, wait in enumerate(["while (PC_IDR & 0x20)", None, "while (!(PC_IDR & 0x20))", None]):
            code = generate(project(peripherals={"SPI": {"max_hz": 1_000_000, "mode": mode}})).files["board.c"]
            self.assertEqual("PC_IDR" in code, wait is not None)
            self.assertIn(wait or "return SPI_DR;", code)
        port = next(p for p in port_setups(CONFIGS["spi-mode-3"], CHIP) if p.port == "C")
        self.assertEqual((port.mask, port.odr, port.ddr, port.cr1, port.cr2), (0xE0, 0x20, 0x60, 0xE0, 0x60))

    def test_i2c_timing(self):
        for f_master, speed, expected in [
            (16_000_000, 100_000, (16, 80, 17, False)),
            (16_000_000, 400_000, (16, 14, 5, True)),
            (8_000_000, 400_000, (8, 7, 3, True)),
            (1_000_000, 100_000, (1, 5, 2, False)),
            (11_059_200, 100_000, (12, 56, 13, False)),
        ]:
            got = compute_i2c(f_master, speed)
            self.assertEqual((got.freqr, got.ccr, got.triser, got.fast), expected)
            self.assertLessEqual(got.hz, speed)
            self.assertGreater(got.hz, speed * 0.9)
        self.assertIsNone(compute_i2c(4_000_000, 400_000))
        self.assertIn("I2C_CCRH = 0x80", generate(CONFIGS["i2c-fast"]).files["board.c"])
        (port,) = port_setups(CONFIGS["i2c"], CHIP)
        self.assertEqual((port.port, port.mask, port.odr, port.ddr, port.cr1), ("B", 0x30, 0x30, 0x30, 0))

    def test_adc_clock(self):
        for f_master, expected in [
            (16_000_000, (2, 4, 4e6)), (10_000_000, (1, 3, 10e6 / 3)), (8_000_000, (0, 2, 4e6)), (2_000_000, (0, 2, 1e6)),
        ]:
            got = compute_adc_clock(f_master, 1_000_000, 4_000_000)
            self.assertEqual((got.spsel, got.divider, got.hz), expected)
        self.assertIsNone(compute_adc_clock(1_900_000, 1_000_000, 4_000_000))

    def test_adc_code(self):
        files = generate(CONFIGS["adc"]).files
        for text in ("ADC_TDRL = 0x0C", "ADC_CR1 = 0x21"):
            self.assertIn(text, files["board.c"])
        self.assertIn("#define AIN2 2  /* PC4 */", files["board.h"])

    def test_two_peripherals_on_one_pin(self):
        for adc, other, text in [
            ("AIN4", pwm(CH2=50), "pin PD3: used by both TIM2_CH2 (PWM) and AIN4 (ADC)"),
            ("AIN5", UART, "pin PD5: used by both UART1_TX and AIN5 (ADC)"),
        ]:
            with self.subTest(text), self.assertRaises(Stm8GenError) as caught:
                generate(project(peripherals={"ADC1": {"channels": [adc]}, **other}))
            self.assertIn(text, str(caught.exception))

    def test_rejected(self):
        for text, make in [
            ("AIN3 (ADC)", lambda: project({"PD2": {"mode": "output-pp"}}, ADC)),
            ("has no AIN9", lambda: project(peripherals={"ADC1": {"channels": ["AIN9"]}})),
            ("listed twice", lambda: project(peripherals={"ADC1": {"channels": ["AIN3", "AIN3"]}})),
            ("list of names", lambda: project(peripherals={"ADC1": {"channels": "AIN3"}})),
            ("at least 2000000 Hz", lambda: project(peripherals=ADC, source="hse-crystal", hse_hz=1_000_000)),
            ("TIM2_CH1", lambda: project({"PD4": {"mode": "output-pp"}}, pwm(CH1=50))),
            ("at least one channel", lambda: project(peripherals=pwm())),
            ("out of range", lambda: project(peripherals=pwm(5_000_000, CH1=50))),
            ("from 0 to 100", lambda: project(peripherals=pwm(CH1=101))),
            ("from 0 to 100", lambda: project(peripherals=pwm(CH1=float("nan")))),
            ("positive integer", lambda: project(peripherals=pwm(0, CH1=50))),
            ("unknown key 'CH4'", lambda: project(peripherals=pwm(CH4=50))),
            ("UART1_TX", lambda: project({"PD5": {"mode": "output-pp"}}, UART)),
            ("UART1_RX", lambda: project({"PD6": {"mode": "input-pullup"}}, UART)),
            ("off with this clock", lambda: project(peripherals={"UART1": {"baud": 121_000}}, hsi_div=8)),
            ("out of range", lambda: project(peripherals={"UART1": {"baud": 2_000_000}})),
            ("positive integer", lambda: project(peripherals={"UART1": {"baud": True}})),
            ("at least 200000 Hz", lambda: project(peripherals=TICK, cpu_div=128)),
            ("must be one of", lambda: project(peripherals={"TIM4": {"mode": "pwm"}})),
            ("must be one of", lambda: project(peripherals={"UART1": {"baud": 9600, "rx_buffer": 20}})),
            ("must be one of", lambda: project(peripherals={"I2C": {"speed_hz": 1000}})),
            ("must be one of", lambda: project(peripherals={"SPI": {"max_hz": 1000000, "mode": 4}})),
            ("positive integer", lambda: project(peripherals={"SPI": {"max_hz": 0}})),
            ("slowest clock at 16000000 Hz is 62500 Hz", lambda: project(peripherals={"SPI": {"max_hz": 62_499}})),
            ("already used by SPI_MISO", lambda: project({"PC7": {"mode": "input-pullup"}}, {"SPI": {"max_hz": 1000000}})),
            ("at least 8000000 Hz", lambda: project(peripherals={"I2C": {"speed_hz": 400_000}}, hsi_div=4)),
            ("already used by I2C_SDA", lambda: project({"PB5": {"mode": "output-od"}}, {"I2C": {"speed_hz": 100_000}})),
            ("unknown key", lambda: project(peripherals={"TIM5": {}})),
        ]:
            with self.subTest(text):
                with self.assertRaises(Stm8GenError) as caught:
                    generate(make())
                self.assertIn(text, str(caught.exception))

    def test_inexact_clock_warns(self):
        cfg = project(peripherals={**TICK, "UART1": {"baud": 9600}}, source="hse-crystal", hse_hz=1_234_567)
        self.assertIn("TIM4", generate(cfg).warnings[0])

    def test_baud_near_the_limit_warns(self):
        self.assertIn("UART1: 115200 baud is +2.12%", generate(project(peripherals=UART, hsi_div=8)).warnings[0])

    def test_receive_buffer_is_optional(self):
        self.assertEqual(CONFIGS["uart"].uart1.rx_buffer, 32)
        code = generate(CONFIGS["uart"]).files["board.c"]
        for text in ("rx_data[32]", "0x1F", "UART1_CR2 = 0x2C", "ENABLE_INTERRUPTS()"):
            self.assertIn(text, code)
        code = generate(CONFIGS["uart-polled"]).files["board.c"]
        for text in ("rx_data", "ISR(", "ENABLE_INTERRUPTS"):
            self.assertNotIn(text, code)

    def test_uart_pins(self):
        (port,) = port_setups(CONFIGS["uart"], CHIP)
        self.assertEqual((port.port, port.mask, port.odr, port.ddr, port.cr1), ("D", 0x60, 0x20, 0x20, 0x60))


class GpioTest(unittest.TestCase):
    def test_register_bits(self):
        setups = {s.port: s for s in port_setups(CONFIGS["hsi"], CHIP)}
        bits = lambda s: (s.mask, s.odr, s.ddr, s.cr1, s.cr2)
        self.assertEqual(bits(setups["A"]), (0x08, 0, 0, 0, 0))
        self.assertEqual(bits(setups["B"]), (0x20, 0x20, 0x20, 0, 0))
        self.assertEqual(bits(setups["C"]), (0x08, 0, 0x08, 0x08, 0x08))
        self.assertEqual(bits(setups["D"]), (0x08, 0, 0, 0x08, 0))


class InterruptTest(TempDirCase):
    def test_registers(self):
        got = [(i.port, i.mask, i.sensitivity, i.irq) for i in port_interrupts(CONFIGS["interrupts"], CHIP)]
        self.assertEqual(got, [("A", 0x02, 0x02, 3), ("B", 0x10, 0x0C, 4), ("C", 0x10, 0x10, 5), ("D", 0x0C, 0x80, 6)])
        self.assertIn("EXTI_CR1 = 0x9E;", generate(CONFIGS["interrupts"]).files["board.c"])

    def test_handler_code_is_never_dropped(self):
        write_files(generate(CONFIGS["interrupt+tick"]).files, self.dir)
        main_c = self.dir / "main.c"
        begin = "    /* USER CODE BEGIN portd_interrupt */\n"
        text = main_c.read_text(encoding="utf-8")
        self.assertIn(begin, text)
        main_c.write_text(text.replace(begin, begin + "    count++;\n"), encoding="utf-8", newline="\n")
        write_files(generate(CONFIGS["interrupts"]).files, self.dir)
        self.assertIn("count++;", main_c.read_text(encoding="utf-8"))
        with self.assertRaises(Stm8GenError) as caught:
            write_files(generate(CONFIGS["tick"]).files, self.dir)
        self.assertIn("portd_interrupt", str(caught.exception))


class WriteTest(TempDirCase):
    def test_user_code_survives(self):
        write_files(generate(CONFIGS["empty"]).files, self.dir)
        main_c = self.dir / "main.c"
        edited = main_c.read_text(encoding="utf-8").replace(
            "/* USER CODE BEGIN loop */\n", "/* USER CODE BEGIN loop */\n        work(); /* ışık */\n"
        )
        main_c.write_text(edited, encoding="utf-8", newline="\n")
        self.assertNotIn("main.c", write_files(generate(CONFIGS["hsi"]).files, self.dir))
        self.assertEqual(main_c.read_text(encoding="utf-8"), edited)
        self.assertEqual(write_files(generate(CONFIGS["hsi"]).files, self.dir), [])

    def assertNothingWritten(self, name, content):
        (self.dir / name).write_text(content, encoding="utf-8")
        with self.assertRaises(Stm8GenError):
            write_files(generate(CONFIGS["hsi"]).files, self.dir)
        self.assertEqual([p.name for p in self.dir.iterdir()], [name])
        self.assertEqual((self.dir / name).read_text(encoding="utf-8"), content)

    def test_vscode_settings(self):
        files = vscode_files(self.dir / "my blink.json", self.dir)
        self.assertEqual(sorted(write_files(files, self.dir)), [".vscode/c_cpp_properties.json", ".vscode/tasks.json"])
        parsed = {name: json.loads(text.split("\n", 1)[1]) for name, text in files.items()}
        build, flash = parsed[".vscode/tasks.json"]["tasks"]
        self.assertEqual((build["args"], flash["args"]), (["build", "my blink.json"], ["flash", "my blink.json"]))
        self.assertEqual(write_files(files, self.dir), [])

        # the user's own settings stay, whatever they contain, and do not stop the rest
        tasks = self.dir / ".vscode/tasks.json"
        tasks.write_bytes(b"{} // \xff")
        (self.dir / ".vscode/c_cpp_properties.json").unlink()
        self.assertEqual(write_files(files, self.dir), [".vscode/c_cpp_properties.json"])
        self.assertEqual(tasks.read_bytes(), b"{} // \xff")

    def test_vscode_separate_output_folder(self):
        text = vscode_files(self.dir / "p.json", self.dir / "out")[".vscode/tasks.json"]
        args = json.loads(text.split("\n", 1)[1])["tasks"][0]["args"]
        self.assertEqual(args, ["build", "../p.json", "-o", "."])
        self.assertNotIn(self.dir.name, text)  # no paths of this computer

    def test_vscode_finds_diagnostics(self):
        pattern = re.compile(PROBLEM_MATCHER["pattern"]["regexp"])
        match = pattern.match(str(Diagnostic("error", "Undefined identifier 'x'", "main.c", 12)))
        self.assertEqual(match.groups(), ("main.c", "12", "error", "Undefined identifier 'x'"))
        self.assertEqual(pattern.match(r"C:\sdk\a.h:3: warning: w")[1], r"C:\sdk\a.h")
        self.assertIsNone(pattern.match("error: program does not fit"))

    def test_refuses_foreign_makefile(self):
        self.assertNothingWritten("Makefile", "all:\n")

    def test_refuses_foreign_main(self):
        self.assertNothingWritten("main.c", "int main(void) {}\n")

    def test_refuses_broken_markers(self):
        self.assertNothingWritten("main.c", "/* USER CODE BEGIN loop */\nx();\n")

    def test_refuses_to_drop_a_block(self):
        self.assertNothingWritten("main.c", "/* USER CODE BEGIN gone */\nx();\n/* USER CODE END gone */\n")


class CliTest(TempDirCase):
    def run_cli(self, text):
        path = self.dir / "p.json"
        path.write_text(text, encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            return main(["generate", str(path)]), err.getvalue()

    def test_errors_are_readable(self):
        self.assertIn("invalid JSON", self.run_cli("{")[1])
        self.assertIn("defined twice", self.run_cli('{"a": 1, "a": 2}')[1])
        code, err = self.run_cli(json.dumps({"schema": 1, "name": "x", "chip": "nope"}))
        self.assertEqual(code, 1)
        self.assertIn("unknown chip", err)

    def run_check(self, **project):
        path = self.dir / "p.json"
        path.write_text(json.dumps({"schema": 1, "name": "x", "chip": "STM8S103F3P6"} | project), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["check", str(path)])
        self.assertEqual([p.name for p in self.dir.iterdir()], ["p.json"])  # nothing written
        return code, out.getvalue(), err.getvalue()

    def test_check_writes_nothing(self):
        code, out, err = self.run_check(pins={"PA1": {"mode": "input-pullup"}})
        self.assertEqual((code, err), (0, ""))
        self.assertIn("ok", out)
        code, out, err = self.run_check(clock={"source": "hse-external", "hse_hz": 16_000_000})
        self.assertEqual(code, 0)
        self.assertIn("warning: option byte OPT4", err)
        code, out, err = self.run_check(pins={"PB5": {"mode": "output-pp"}})
        self.assertEqual((code, out), (1, ""))
        self.assertIn("error: pin PB5: is true open-drain", err)


class ExampleTest(unittest.TestCase):
    def test_saving_keeps_everything(self):
        for name, cfg in CONFIGS.items():
            with self.subTest(name):
                self.assertEqual(parse_project(project_to_dict(cfg)), cfg)

    def test_examples_are_valid(self):
        paths = list((Path(__file__).parents[1] / "examples").glob("*/*.json"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(path.name):
                generate(load_project(path))


class CompileTest(TempDirCase):
    """Compiles every config, using every label macro and board function."""

    # called as statements, and used as values
    ACTIONS = ["delay_ms(1)", "uart1_write(1)", 'uart1_print("x")'] + [f"pwm_ch{n}_set(PWM_PERIOD / 4)" for n in (1, 2, 3)]
    VALUES = ["spi_transfer(0x9F)", "i2c_write(1, 0, 0)", "i2c_read(1, 0, 1)", "i2c_write_read(1, 0, 1, 0, 2)", "adc_read(2)", "millis()", "uart1_available()", "uart1_overflow()", "uart1_read()"]

    def build(self, name, compile_one, link):
        out = self.dir / name
        files = generate(CONFIGS[name]).files
        header = files["board.h"]
        values = re.findall(r"#define (\w+_(?:READ|HIGH|LOW|TOGGLE)\(\))", header) + self.VALUES
        lines = [f"(void)({c});\n" for c in values if f" {c.split('(')[0]}(" in header]
        lines += [f"{c};\n" for c in self.ACTIONS if f" {c.split('(')[0]}(" in header]
        files["main.c"] = files["main.c"].replace(
            "/* USER CODE BEGIN loop */\n",
            "/* USER CODE BEGIN loop */\n" + "".join(lines))
        write_files(files, out)
        output = ""
        for command in [compile_one("main.c"), compile_one("board.c"), *link]:
            run = subprocess.run(command, cwd=out, capture_output=True, text=True)
            output += run.stdout + run.stderr
            if run.returncode:
                return f"exit {run.returncode}: {output}"
        return output if "warning" in output.lower() else ""

    def compile_all(self, compile_one, link=()):
        with ThreadPoolExecutor(4) as pool:
            jobs = zip(CONFIGS, pool.map(self.build, CONFIGS, itertools.repeat(compile_one), itertools.repeat(link)))
            for name, problem in jobs:
                with self.subTest(name):
                    self.assertEqual(problem, "")

    @unittest.skipUnless(shutil.which("sdcc"), "sdcc not installed")
    def test_sdcc(self):
        flags = ["sdcc", "-mstm8", "--std-c99", "--opt-code-size"]
        self.compile_all(
            lambda f: flags + ["-c", f],
            [["sdcc", "-mstm8", "--out-fmt-ihx", "--code-size", "8192", "-o", "t.ihx", "main.rel", "board.rel"]],
        )
        for name, cfg in CONFIGS.items():
            if cfg.i2c_hz:  # the compiler must not move these register accesses out of the protected parts
                asm = (self.dir / name / "board.asm").read_text()
                code = asm[asm.index("_i2c_receive:"):asm.index("_i2c_write_read:")]
                code = re.sub(r";.*", "", code)
                parts = [re.findall("0x52(?:11|16|19)", p) for p in re.findall(r"\bsim\b(.*?)\brim\b", code, re.S)]
                self.assertEqual(
                    parts,
                    [["0x5219", "0x5211", "0x5211"], ["0x5211", "0x5216"], ["0x5216", "0x5211", "0x5216"]],
                )
        # the linker must have put each handler in its vector
        for name, cfg in CONFIGS.items():
            handlers = {f"port{i.port.lower()}_isr": i.irq for i in port_interrupts(cfg, CHIP)}
            if cfg.tick:
                handlers["tim4_isr"] = 23
            if cfg.uart1 and cfg.uart1.rx_buffer:
                handlers["uart1_rx_isr"] = 18
            if not handlers:
                continue
            image = {}
            for line in (self.dir / name / "t.ihx").read_text().split():
                raw = bytes.fromhex(line[1:])
                if raw[3] == 0:
                    image.update(enumerate(raw[4:4 + raw[0]], raw[1] << 8 | raw[2]))
            symbols = (self.dir / name / "t.map").read_text()
            for handler, irq in handlers.items():
                vector = 0x8008 + 4 * irq
                target = int.from_bytes(bytes(image[vector + 1 + i] for i in range(3)), "big")
                self.assertEqual(image[vector], 0x82)
                self.assertRegex(symbols, rf"0*{target:X}\s+_{handler}")

    @unittest.skipUnless(shutil.which("cxstm8"), "COSMIC cxstm8 not installed")
    def test_cosmic(self):
        self.compile_all(lambda f: ["cxstm8", f])


if __name__ == "__main__":
    unittest.main()
