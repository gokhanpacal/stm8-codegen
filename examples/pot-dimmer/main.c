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
        /* Potentiometer between 3V3 and GND, wiper on PD2; LED with a resistor from PD4 to GND */
        pwm_ch1_set((uint16_t)((uint32_t)adc_read(AIN3) * PWM_PERIOD / ADC_MAX));
        /* USER CODE END loop */
    }
}
