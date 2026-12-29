#include "board.h"
/* Code between USER CODE BEGIN and END is kept when this file is regenerated. */

/* USER CODE BEGIN includes */
/* USER CODE END includes */

/* USER CODE BEGIN globals */
/* USER CODE END globals */

void main(void)
{
    board_init();

    /* USER CODE BEGIN init */
    /* USER CODE END init */

    while (1) {
        /* USER CODE BEGIN loop */
        /* Connect PC6 (MOSI) to PC7 (MISO): every byte sent must come back. The LED is on if it does. */
        uint8_t value = 0, wrong = 0;

        do {
            if (spi_transfer(value) != value) {
                wrong = 1;
            }
        } while (++value);
        if (wrong) {
            LED_HIGH();
            uart1_print("SPI: no loopback, connect PC6 to PC7\r\n");
        } else {
            LED_LOW();
            uart1_print("SPI: OK\r\n");
        }
        delay_ms(1000);
        /* USER CODE END loop */
    }
}
