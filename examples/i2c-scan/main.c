#include "board.h"
/* Code between USER CODE BEGIN and END is kept when this file is regenerated. */

/* USER CODE BEGIN includes */
/* USER CODE END includes */

/* USER CODE BEGIN globals */
static void print_hex(uint8_t value)
{
    static const char digits[] = "0123456789ABCDEF";

    uart1_print("0x");
    uart1_write(digits[value >> 4]);
    uart1_write(digits[value & 0x0F]);
}
/* USER CODE END globals */

void main(void)
{
    board_init();

    /* USER CODE BEGIN init */
    /* USER CODE END init */

    while (1) {
        /* USER CODE BEGIN loop */
        /* Lists the devices on the bus every 3 seconds. Open the serial port at 115200 baud. */
        uint8_t address, found = 0, result = I2C_OK;

        uart1_print("I2C devices:");
        for (address = 0x08; address < 0x78; address++) {
            result = i2c_write(address, 0, 0);
            if (result == I2C_OK) {
                uart1_write(' ');
                print_hex(address);
                found++;
            } else if (result != I2C_NACK) {
                break;
            }
        }
        if (address < 0x78) {
            uart1_print(result == I2C_TIMEOUT ? " bus stuck: check wiring and pull-ups" : " bus error");
        } else if (!found) {
            uart1_print(" none");
        }
        uart1_print("\r\n");
        delay_ms(3000);
        /* USER CODE END loop */
    }
}
