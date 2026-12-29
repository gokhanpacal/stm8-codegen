# stm8-codegen

[![Tests](https://github.com/gokhanpacal/stm8-codegen/actions/workflows/tests.yml/badge.svg)](https://github.com/gokhanpacal/stm8-codegen/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**STM8CubeMX shows you the configuration. stm8-codegen writes the code.**

An open-source, CubeMX-style editor and code generator for STM8S, built for the free
[SDCC](https://sdcc.sourceforge.net) compiler. Click the pins, set the clock, press Flash.

![The editor: pin map, pin settings and generated code](docs/screenshot.png)

- **Plain C.** Direct register access, no Standard Peripheral Library and no patches for SDCC.
- **Small.** An LED blink with a 1 ms tick is 382 bytes of flash.
- **Catches mistakes early.** Pin conflicts, push-pull on a true open-drain pin or a baud rate
  the clock cannot reach are reported before you compile.
- **Keeps your code.** `USER CODE` blocks in `main.c` survive regeneration.
- **One key from editor to chip.** Generate, build and flash over ST-Link.
- **Ready for VS Code.** Build and flash tasks, clickable errors and code completion.
- **Works without the editor.** Everything is also on the command line, from a readable JSON file.

## Status

Early, but it runs on real hardware.

| | Generated | Run on an STM8S103F3 |
|---|---|---|
| Internal clock (HSI) and dividers | yes | at 16 MHz |
| External clock (HSE) | yes | not yet |
| GPIO | yes | outputs, and an input with pull-up |
| 1 ms tick: `millis()`, `delay_ms()` (TIM4) | yes | yes |
| UART1 with receive buffer | yes | echo to a PC at 115200 baud |
| PWM on three channels (TIM2) | yes | 1 kHz, 0 to 100% |
| ADC, 10-bit, five inputs | yes | 0 V and 3.3 V on AIN3; other inputs and mid-scale not yet |
| Pin interrupts | yes | rising and falling edges on PD3 |
| I2C master, 100 and 400 kHz | yes | reads, writes and stuck-bus recovery with a TCA9548A at both speeds; the order of received bytes not yet |
| SPI master | yes | mode 0 from 62.5 kHz to 8 MHz with an ADXL373, reads and writes; modes 1 to 3 not yet |

Supported chip: **STM8S103F3P6** (TSSOP20). Chips are described in JSON files;
[adding one](CONTRIBUTING.md#adding-a-chip) is a good first contribution.

## Quick start

You need Python 3.10+ and [SDCC](https://sdcc.sourceforge.net).

```
git clone https://github.com/gokhanpacal/stm8-codegen.git
cd stm8-codegen
pip install -e .[gui]
stm8gen gui examples/blink/blink.json
```

Click a pin to set it up, then press **Generate** (F5), **Build** (F7) or **Flash** (F8).
Each one includes the steps before it. Write your own code in `main.c`, between the
`USER CODE BEGIN` and `END` comments:

```c
while (1) {
    /* USER CODE BEGIN loop */
    LED_TOGGLE();
    delay_ms(500);
    /* USER CODE END loop */
}
```

Every `.c` file in the project folder is compiled. The other generated files are overwritten.

### Flashing

Flash uses an ST-Link V2 and ST's STVP, which is part of
[STVD](https://www.st.com/en/development-tools/stvd-stm8.html), so it is Windows only. It replaces the
program in the chip and leaves EEPROM and option bytes alone.

| ST-Link | Board |
|---|---|
| SWIM | SWIM (PD1) |
| RST | NRST |
| GND | GND |
| 3.3V | 3V3 |

If the chip does not answer, measure its supply first: it needs at least 2.95 V.

On other systems the generated `Makefile` is an alternative: `make` uses SDCC, `make flash` uses
stm8flash (not tested yet).

### VS Code

Generating also writes `tasks.json` and `c_cpp_properties.json` to `.vscode`. Open the project folder
itself in VS Code, not a folder above it:

- **Ctrl+Shift+B** generates and builds. Errors appear in the Problems panel; click one to go to its line.
- **Terminal > Run Task > stm8gen: flash** also programs the chip.
- With Microsoft's C/C++ extension, completion knows the generated functions and SDCC's keywords are not
  marked as errors.

The tasks need `stm8gen` on your PATH. If you already have one of these files, it is left alone. To change a
generated one, delete its first line and it is yours. Tried on Windows; not yet on Linux or macOS.

### Command line

```
stm8gen generate project.json
stm8gen build project.json
stm8gen flash project.json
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
    "ADC1": { "channels": ["AIN3"] },
    "TIM2": { "mode": "pwm", "frequency_hz": 1000, "channels": { "CH1": { "duty": 25 } } },
    "TIM4": { "mode": "tick-1ms" },
    "UART1": { "baud": 115200, "rx_buffer": 32 }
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
| `interrupt` | `falling`, `rising`, `both` (inputs; the same for all pins of a port) |
| `ADC1.channels` | `AIN2` (PC4), `AIN3` (PD2), `AIN4` (PD3), `AIN5` (PD5), `AIN6` (PD6) |
| `I2C.speed_hz` | 100000, 400000 |
| `SPI.max_hz` | fastest clock the device allows; you get the nearest one that is not above it |
| `SPI.mode` | 0 (default) to 3 |
| `UART1.rx_buffer` | 0 (none), 16, 32 (default), 64 or 128 bytes of RAM |
| `TIM2.channels` | `CH1` (PD4), `CH2` (PD3), `CH3` (PA3), each with a start `duty` in percent |

What you get in C:

| Setting | Code |
|---|---|
| Label `LED` | `LED_HIGH()`, `LED_LOW()`, `LED_TOGGLE()`, `LED_READ()` |
| `interrupt` on a pin of port D | calls `portd_interrupt()`, which you fill in in `main.c` |
| `ADC1` | `adc_read(AIN3)`, from 0 to `ADC_MAX` (the supply voltage) |
| `I2C` (SCL PB4, SDA PB5) | `i2c_write()`, `i2c_read()`, `i2c_write_read()`; each returns `I2C_OK` or what went wrong |
| `SPI` (SCK PC5, MOSI PC6, MISO PC7) | `spi_transfer()` sends a byte and returns the one received; use any output as chip select |
| `TIM2` | `PWM_PERIOD`, `pwm_ch1_set()` to `pwm_ch3_set()`: 0 is off, `PWM_PERIOD / 4` is 25% |
| `TIM4` | `millis()`, `delay_ms()` |
| `UART1` (8N1, TX PD5, RX PD6) | `uart1_write()`, `uart1_print()`, `uart1_available()`, `uart1_read()`, `uart1_overflow()` |

Received bytes wait in the buffer until you read them. `uart1_overflow()` tells you if it was full and
bytes were lost. The buffer covers bursts, not a stream that stays faster than your program: the internal
clock can be 1% off, so echoing thousands of bytes without a pause will eventually lose some. With `rx_buffer` 0, read each byte before the next one arrives.
I2C needs pull-up resistors on both lines, about 4.7k; most modules have them. PB5 also drives the LED
on the common blue board, so the LED flickers with the bus.

You get a warning when the tick or baud rate is not exact enough, and an error when the baud rate
would be more than 2.5% off.

## Contributing

Bug reports, chips and peripherals are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Not affiliated with STMicroelectronics.
