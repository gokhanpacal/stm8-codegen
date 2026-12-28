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
    uart1_print("stm8gen echo\r\n");
    /* USER CODE END init */

    while (1) {
        /* USER CODE BEGIN loop */
        uart1_write(uart1_read());
        LED_TOGGLE();
        /* USER CODE END loop */
    }
}
