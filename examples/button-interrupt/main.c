#include "board.h"
/* Code between USER CODE BEGIN and END is kept when this file is regenerated. */

/* USER CODE BEGIN includes */
/* USER CODE END includes */

/* USER CODE BEGIN globals */
static volatile uint8_t edge;   /* set by the interrupt, cleared in the loop */
static uint8_t was_up = 1;
/* USER CODE END globals */

/* Runs on either edge of PD3 (BUTTON). Keep it short; do not call delay_ms() here. */
void portd_interrupt(void)
{
    /* USER CODE BEGIN portd_interrupt */
    edge = 1;
    /* USER CODE END portd_interrupt */
}

void main(void)
{
    board_init();

    /* USER CODE BEGIN init */
    /* USER CODE END init */

    while (1) {
        /* USER CODE BEGIN loop */
        /* PD3 to GND toggles the LED. Contacts bounce when they close and when they open,
           so decide only after 20 ms without another edge. */
        if (edge) {
            edge = 0;
            delay_ms(20);
            if (!edge) {
                uint8_t up = BUTTON_READ();

                if (was_up && !up) {
                    LED_TOGGLE();
                }
                was_up = up;
            }
        }
        /* USER CODE END loop */
    }
}
