import contextlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stm8gen.cli import main
from stm8gen.core.chip import load_chip
from stm8gen.core.errors import Stm8GenError
from stm8gen.toolchain import sdcc, stvp

CHIP = load_chip("STM8S103F3P6")

try:
    sdcc.find_sdcc()
    HAVE_SDCC = True
except Stm8GenError:
    HAVE_SDCC = False


class ParseTest(unittest.TestCase):
    def test_messages(self):
        # real SDCC 4.6.0 output
        found = sdcc.parse_output(
            "a.c:1: error 20: Undefined identifier 'y'\n"
            "a.c:1: warning 85: in function main unreferenced local variable : 'x'\n"
            "b.c:3: syntax error: token -> '}' ; column 28\n"
            "d.c:1:10: fatal error: yok.h: No such file or directory\n"
            '    1 | #include "yok.h"\n'
            "\n?ASlink-Warning-Undefined Global _foo referenced by module c\n"
        )
        self.assertEqual(
            [str(d) for d in found],
            [
                "a.c:1: error: Undefined identifier 'y'",
                "a.c:1: warning: in function main unreferenced local variable : 'x'",
                "b.c:3: error: syntax error: token -> '}' ; column 28",
                "d.c:1: error: yok.h: No such file or directory",
                "error: Undefined Global _foo referenced by module c",
            ],
        )


@unittest.skipUnless(HAVE_SDCC, "sdcc not installed")
class BuildTest(unittest.TestCase):
    def setUp(self):
        # a space and Turkish letters in the path, as in real user folders
        self.dir = Path(tempfile.mkdtemp(prefix="stm8 ışık "))
        self.addCleanup(shutil.rmtree, self.dir)

    def build(self, **files):
        for stem, text in files.items():
            (self.dir / f"{stem}.c").write_text(text, encoding="utf-8")
        return sdcc.build(self.dir, "t", CHIP)

    def test_good_build_includes_extra_files(self):
        result = self.build(main="void f(void);\nvoid main(void) { f(); }\n", extra="void f(void) { }\n")
        self.assertTrue(result.ok, result.output)
        self.assertTrue(result.hex_path.is_file())
        self.assertGreater(result.flash_used, 0)

    def test_failures_leave_no_hex(self):
        self.assertTrue(self.build(main="void main(void) { }\n").ok)
        for text, source in [
            ("Undefined identifier", "void main(void) { y = 1; }\n"),
            ("Undefined Global", "void f(void);\nvoid main(void) { f(); }\n"),
            ("does not fit", "const char k[9000] = {1};\nvoid main(void) { }\n"),
        ]:
            with self.subTest(text):
                result = self.build(main=source)
                self.assertFalse(result.ok)
                self.assertIsNone(result.hex_path)
                self.assertIn(text, "\n".join(map(str, result.diagnostics)))
                self.assertFalse((self.dir / "build" / "t.hex").exists())

    def test_missing_main(self):
        with self.assertRaises(Stm8GenError):
            self.build(other="int x;\n")


class FlashTest(unittest.TestCase):
    def flash(self, output):
        with mock.patch.object(stvp, "find_stvp", return_value=Path("stvp.exe")), \
             mock.patch.object(stvp, "run", return_value=(1, output)) as run:
            stvp.flash(Path("t.hex"), CHIP)
        return run.call_args.args[0]

    def test_success_is_judged_by_program_memory(self):
        command = self.flash("<<< Verifying PROGRAM MEMORY succeeds\n<<< Verifying DATA MEMORY fails\n")
        self.assertIn("-no_progOption", command)
        self.assertIn("-no_progData", command)

    def test_failures(self):
        for output, text in [
            ("(API) ERROR : Cannot communicate with the device !", "does not answer"),
            ("(API) ERROR : Something else", "Something else"),
            ("", "programming failed"),
        ]:
            with self.subTest(text), self.assertRaisesRegex(Stm8GenError, text):
                self.flash(output)


class FlashHexTest(unittest.TestCase):
    GOOD = ":0480000082008080FA\n:00000001FF\n"

    def flash(self, text, *args):
        with tempfile.TemporaryDirectory() as folder, mock.patch("stm8gen.cli.flash") as flash:
            path = Path(folder) / "t.hex"
            path.write_text(text, encoding="ascii")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["flash", str(path), *args])
            return code, flash.call_count, out.getvalue() + err.getvalue()

    def test_programs_an_existing_file(self):
        code, calls, text = self.flash(self.GOOD, "--chip", "STM8S103F3P6")
        self.assertEqual((code, calls), (0, 1))
        self.assertIn("4 of 8192 bytes", text)

    def test_refuses_before_programming(self):
        chip = ("--chip", "STM8S103F3P6")
        for text, args, message in [
            (self.GOOD, (), "--chip"),
            (self.GOOD.replace("80FA", "80FB"), chip, "not a complete"),
            (self.GOOD.splitlines()[0], chip, "not a complete"),
            (":00000001FF\n", chip, "no data"),
            (":01A00000005F\n:00000001FF\n", chip, "does not fit"),
            ("", chip, "not a complete"),
        ]:
            with self.subTest(message):
                code, calls, output = self.flash(text, *args)
                self.assertEqual((code, calls), (1, 0))
                self.assertIn(message, output)


if __name__ == "__main__":
    unittest.main()
