"""Editor languages. English is the text in the code itself; the others are in languages/*.json.

Each file has two tables with the English text as the key. {} stands for a value. "editor" is for texts
passed to tr(); "messages" is for finished messages of the core and the toolchain, see tr_message().
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from PySide6.QtCore import QLocale

FOLDER = Path(__file__).parent / "languages"
_files = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(FOLDER.glob("*.json"))}
LANGUAGES = {"en": "English"} | {code: data["name"] for code, data in _files.items()}

_language = "en"
_texts: dict[str, str] = {}
_patterns: list[tuple[re.Pattern, str]] = []


def set_language(language: str) -> None:
    global _language, _texts, _patterns
    _language = language if language in LANGUAGES else "en"
    data = _files.get(_language, {"editor": {}, "messages": {}})
    _texts = data["editor"] | data["messages"]
    _patterns = [
        (re.compile("(.+?)".join(re.escape(part) for part in text.split("{}")), re.DOTALL), text)
        for text in data["messages"]
        if "{}" in text
    ]
    locale = QLocale(_language)
    # digits are never grouped: 16.000 and 16,000 mean different things in different countries
    locale.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
    QLocale.setDefault(locale)


def language() -> str:
    return _language


def system_language() -> str:
    code = QLocale.system().name().split("_")[0]
    return code if code in LANGUAGES else "en"


def tr(text: str, *values) -> str:
    text = _texts.get(text, text)
    return text.format(*values) if values else text


def number(text: str) -> str:
    """A formatted number with the decimal separator of the language."""
    return text.replace(".", QLocale().decimalPoint())


def tr_message(text: str) -> str:
    """Translate a finished message; one that is not in the table stays in English."""
    if text in _texts:
        return tr(text)
    for pattern, key in _patterns:
        if match := pattern.fullmatch(text):
            return tr(key, *(tr(" and ").join(tr(part) for part in v.split(" and ")) for v in match.groups()))
    return text
