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
        /* LED with a resistor from PD4 to GND: fades in and out in 2 s */
        uint16_t step;

        for (step = 0; step < 100; step++) {
            pwm_ch1_set(PWM_PERIOD / 100 * step);
            delay_ms(10);
        }
        for (step = 100; step > 0; step--) {
            pwm_ch1_set(PWM_PERIOD / 100 * step);
            delay_ms(10);
        }
        /* USER CODE END loop */
    }
}
