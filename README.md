# stm8-codegen

Open-source CubeMX-style code generator for STM8S, built for SDCC.

STM8CubeMX shows you the configuration. stm8-codegen writes the code: plain C
with direct register access, no Standard Peripheral Library needed.

**Status: early.** Supports the STM8S103F3P6 (TSSOP20): clock, GPIO, 1 ms tick (TIM4) and UART1.
Generated code is compile-tested with SDCC 4.6.0. Clock (HSI), GPIO, tick and UART1 have run on a real STM8S103F3; HSE has not.

## Usage

Needs Python 3.10+. Building needs [SDCC](https://sdcc.sourceforge.net).
Flashing needs an ST-Link and ST's STVP (part of STVD), so it is Windows only. The generated Makefile
is an alternative for other systems: `make` uses SDCC and `make flash` uses stm8flash (not tested yet).

```
pip install -e .[gui]
stm8gen gui examples/blink/blink.json
```

In the editor, click a pin to set it up. Generate writes the code, Build also compiles it and
Flash also programs the chip. The same steps work without the editor:

```
stm8gen generate examples/blink/blink.json
stm8gen build examples/blink/blink.json
stm8gen flash examples/blink/blink.json
```

## Project file

```json
{
  "schema": 1,
  "name": "blink",
  "chip": "STM8S103F3P6",
  "clock": { "source": "hsi", "hsi_div": 1, "cpu_div": 1 },
  "pins": {
    "PB5": { "label": "LED", "mode": "output-od", "initial": "high" },
    "PD3": { "label": "BUTTON", "mode": "input-pullup" }
  },
  "peripherals": {
    "TIM4": { "mode": "tick-1ms" },
    "UART1": { "baud": 115200 }
  }
}
```

| Setting | Values |
|---|---|
| `clock.source` | `hsi`, `hse-crystal`, `hse-external` (HSE also needs `hse_hz`) |
| `clock.hsi_div` | 1, 2, 4, 8 |
| `clock.cpu_div` | 1 to 128, powers of two |
| `mode` | `input-floating`, `input-pullup`, `output-pp`, `output-od` |
| `initial` | `low`, `high` (outputs) |
| `speed` | `slow`, `fast` (outputs) |

A label such as `LED` gives you `LED_HIGH()`, `LED_LOW()`, `LED_TOGGLE()` and `LED_READ()`.

`TIM4` gives you `millis()` and `delay_ms()`. `UART1` (8N1, TX on PD5, RX on PD6) gives you
`uart1_write()`, `uart1_print()`, `uart1_available()` and `uart1_read()`; receiving is polled,
without a buffer. You get a warning when the clock cannot hit the tick or baud rate closely
enough, and an error when the baud rate would be more than 2.5% off.

Configurations the chip cannot do are rejected, for example push-pull on PB4/PB5,
which are true open-drain.

Every `.c` file in the project folder is compiled. Your code goes in `main.c` between the `USER CODE BEGIN` and `END` comments and is kept
when you regenerate. The other files are overwritten.

## Tests

```
python -m unittest discover -s tests
```

Tests that need SDCC, COSMIC `cxstm8` or PySide6 are skipped when it is missing.
