<div align="center">

<img src="docs/logo.svg" width="110" alt="">

# stm8-codegen

**STM8CubeMX shows you the configuration. stm8-codegen writes the code.**

An open-source, CubeMX-style editor and code generator for STM8S.<br>
Click the pins, set the clock, press Flash.

[![Tests](https://github.com/gokhanpacal/stm8-codegen/actions/workflows/tests.yml/badge.svg)](https://github.com/gokhanpacal/stm8-codegen/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-2563eb.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-7c3aed.svg)
[![Compiler: SDCC](https://img.shields.io/badge/compiler-SDCC-15803d.svg)](https://sdcc.sourceforge.net)
![Languages](https://img.shields.io/badge/editor-EN%20%C2%B7%20TR%20%C2%B7%20DE%20%C2%B7%20FR%20%C2%B7%20ES-b45309.svg)

[Quick start](#quick-start) · [Examples](#examples) · [What works](#status) · [Reference](docs/reference.md) · [Contributing](CONTRIBUTING.md)

<img src="docs/demo.gif" width="900" alt="Setting up pins and peripherals, a pin conflict turning red, switching theme and language, and building">

</div>

## Why

| | |
|---|---|
| ⚡ **One key from editor to chip** | Generate, build and flash over ST-Link. |
| 🧩 **The peripherals you need first** | GPIO, pin interrupts, 1 ms tick, UART, PWM, ADC, I2C and SPI. |
| 🛑 **Catches mistakes early** | Pin conflicts, push-pull on a true open-drain pin or a baud rate the clock cannot reach are reported before you compile. |
| 🪶 **Small, plain C** | Direct register access, no Standard Peripheral Library. An LED blink with a 1 ms tick is 382 bytes of flash. |
| 🔒 **Keeps your code** | `USER CODE` blocks in `main.c` survive regeneration. |
| 🛠️ **Ready for VS Code** | Build and flash tasks, clickable errors and code completion. |
| 🌍 **Light, dark, five languages** | English, Türkçe, Deutsch, Français and Español. |
| ⌨️ **Works without the editor** | Everything is also on the command line, from a readable JSON file. |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/editor-dark.png">
  <img src="docs/editor-light.png" alt="The editor: pin map, peripheral settings and generated code">
</picture>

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
The [reference](docs/reference.md) lists every setting and the functions you get for it.

If two things want the same pin, it turns red and nothing is generated until you fix it.

## Examples

| Example | What it does |
|---|---|
| [blink](examples/blink) | Blinks the LED; connect PD3 to GND to blink slower |
| [button-interrupt](examples/button-interrupt) | A button on PD3 toggles the LED, debounced |
| [uart-echo](examples/uart-echo) | Sends back what it receives at 115200 baud |
| [pwm-fade](examples/pwm-fade) | Fades an LED on PD4 |
| [pot-dimmer](examples/pot-dimmer) | A potentiometer on PD2 dims an LED on PD4 |
| [i2c-scan](examples/i2c-scan) | Lists the I2C devices on the bus over UART |
| [spi-loopback](examples/spi-loopback) | Tests the SPI with one wire from PC6 to PC7 |

## Tools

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
stm8gen check project.json      # writes nothing
stm8gen generate project.json
stm8gen build project.json
stm8gen flash project.json
stm8gen flash firmware.hex --chip STM8S103F3P6
```

The last one programs a file that is already built, by any toolchain.

## Contributing

Bug reports, chips and peripherals are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Not affiliated with STMicroelectronics.
