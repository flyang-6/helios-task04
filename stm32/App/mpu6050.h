#ifndef MPU6050_H
#define MPU6050_H

#include <stdint.h>

/* 7 位地址 0x68（AD0 接地）-> 8 位 0xD0 */
#define MPU_ADDR8 0xD0u

typedef struct {
    int16_t ax, ay, az;
    int16_t gx, gy, gz;
} MPU_Raw;

/* 把 PB8/PB9 配成开漏输出，用软件 I2C 驱动（本工程没有使能 HAL I2C） */
void MPU_BusInit(void);

/* 0 = 成功；1 = I2C 不通；2 = WHO_AM_I 不认识 */
int MPU_Init(void);

/* 0 = 成功，读 14 字节（加速度 + 温度 + 陀螺） */
int MPU_ReadRaw(MPU_Raw *r);

/* 最近一次读到的 WHO_AM_I：0x68 = MPU6050，0x70 = MPU6500/9250（兼容） */
uint8_t MPU_WhoAmI(void);

/* 初始化后回读到的量程寄存器（校验配置是否真的写进去了） */
extern uint8_t MPU_AccelCfg;
extern uint8_t MPU_GyroCfg;

#endif /* MPU6050_H */
