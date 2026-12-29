# Contributing

## Setup

```
pip install -e .[gui]
python -m unittest discover -s tests
```

Tests that need SDCC, COSMIC `cxstm8` or PySide6 are skipped when it is missing. Please run them with
SDCC installed if you change anything that ends up in generated code.

## Where things are

| Folder | What |
|---|---|
| `src/stm8gen/chips` | One JSON file per chip |
| `src/stm8gen/core` | Project file, hardware rules, clock and baud arithmetic, generation. No Qt here |
| `src/stm8gen/templates` | The generated C code, as Jinja2 templates |
| `src/stm8gen/toolchain` | Runs SDCC and STVP |
| `src/stm8gen/gui` | The PySide6 editor |

Hardware rules belong in `core/validate.py`, so the command line and the editor both follow them.

## Adding a chip

1. Copy `src/stm8gen/chips/stm8s103f3p6.json` and name it after the full part number.
2. Fill it in from the ST datasheet, not from another project, and put the document number and
   table numbers in `source`.
3. Check the pin table closely: `pull_up` and `push_pull` are false on true open-drain pins, and
   `fast` is false on pins with output speed O1.
4. Add the chip to the tests and say in the pull request whether you ran it on hardware.

The editor draws packages with pins on two sides. Generated code currently covers ports A to D and
assumes 16 MHz without flash wait states, so faster or larger chips need work in `core` too.

## Pull requests

Keep them to one topic, add a test for each new rule or calculation, and mention what you tested on
real hardware.

## Adding or fixing a language

The editor's texts are in `src/stm8gen/gui/languages`, one JSON file for each language. To add one, copy
`de.json` to the [two-letter code](https://en.wikipedia.org/wiki/List_of_ISO_639_language_codes) of your
language, change `name` and translate the right-hand side; no code is needed. `{}` stands for a value and must
stay; write `{1}` and `{0}` if your language needs another order. `python -m unittest tests.test_i18n` tells you
if something is missing. Corrections from native speakers are very welcome.
