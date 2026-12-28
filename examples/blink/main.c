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
        LED_TOGGLE();
        delay_ms(BUTTON_READ() ? 500 : 1500);   /* PD3 to GND: blink slower */
        /* USER CODE END loop */
    }
}
