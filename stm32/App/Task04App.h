#ifndef TASK04_APP_H
#define TASK04_APP_H

#ifdef __cplusplus
extern "C" {
#endif

/* 初始化：DWT、软件 I2C、MPU6050（main 里调用一次） */
void Task04_Init(void);

/* TIM6 100 Hz 中断里调用，只置标志 */
void Task04_OnTick(void);

/* 主循环里反复调用，非阻塞 */
void Task04_Loop(void);

#ifdef __cplusplus
}
#endif

#endif /* TASK04_APP_H */
