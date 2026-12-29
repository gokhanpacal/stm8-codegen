# Reference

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

## Generated code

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
