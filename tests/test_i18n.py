"""Every text of the editor has a translation in every language file."""

import ast
import json
import re
import unittest
from pathlib import Path

SOURCE = Path(__file__).parents[1] / "src" / "stm8gen"
FILES = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (SOURCE / "gui" / "languages").glob("*.json")}


def template(node) -> str | None:
    """The text of a string or f-string, with {} for each value."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


def calls(path: Path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and node.args:
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            yield name, template(node.args[0])


class LanguageFileTest(unittest.TestCase):
    def test_all_files_have_the_same_texts(self):
        self.assertGreaterEqual(set(FILES), {"tr", "de", "fr", "es"})
        for language, data in FILES.items():
            for part in ("editor", "messages"):
                with self.subTest(language=language, part=part):
                    self.assertEqual(set(data[part]), set(FILES["tr"][part]))

    def test_values_fit(self):
        for language, data in FILES.items():
            for text, translated in (data["editor"] | data["messages"]).items():
                with self.subTest(language=language, text=text):
                    self.assertTrue(translated.strip())
                    self.assertEqual(len(re.findall(r"\{\d?\}", translated)), text.count("{}"))
                    translated.format(*"abcdef")  # raises if {} and {1} are mixed

    def test_editor_texts_are_in_the_files(self):
        for path in (SOURCE / "gui").glob("*.py"):
            for name, text in calls(path):
                if name == "tr" and text:
                    self.assertIn(text, FILES["tr"]["editor"], path.name)

    def test_hardware_messages_are_in_the_files(self):
        texts = [text for name, text in calls(SOURCE / "core" / "validate.py") if name == "append" and text]
        self.assertGreater(len(texts), 20)
        for text in texts:
            if ":" in text:
                self.assertIn(text, FILES["tr"]["messages"])
