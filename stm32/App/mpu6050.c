/* MPU6050 驱动 —— 软件 I2C（PB8=SCL, PB9=SDA，开漏 + 内部上拉）
 *
 * 为什么不用 HAL_I2C：本工程的 CubeMX 配置没使能 I2C，加 HAL I2C 要改 ioc 重新生成；
 * 软件 I2C 只要两个 GPIO，不动 CubeMX，也不需要 hal_conf 里的 I2C 开关。
 *
 * 时序用 DWT 周期计数器做延时，和编译优化等级无关（-O0/-O2 都是 400 kHz 左右）。
 */

#include "mpu6050.h"

#include "main.h"

#define SCL_PORT GPIOB
#define SCL_PIN  GPIO_PIN_8
#define SDA_PORT GPIOB
#define SDA_PIN  GPIO_PIN_9

/* 半周期 = DLY_CYCLES / 168MHz ≈ 1.2us -> 约 400 kHz（MPU6050 上限） */
#define DLY_CYCLES 200u

#define SCL_HI() (SCL_PORT->BSRR = (uint32_t)SCL_PIN)
#define SCL_LO() (SCL_PORT->BSRR = (uint32_t)SCL_PIN << 16)
#define SDA_HI() (SDA_PORT->BSRR = (uint32_t)SDA_PIN)
#define SDA_LO() (SDA_PORT->BSRR = (uint32_t)SDA_PIN << 16)
#define SDA_IN() ((SDA_PORT->IDR & (uint32_t)SDA_PIN) != 0u)

static uint8_t s_id = 0u;

uint8_t MPU_AccelCfg = 0u;
uint8_t MPU_GyroCfg = 0u;

static void i2c_bus_clear(void);

static inline void dly(void)
{
    uint32_t t0 = DWT->CYCCNT;
    while ((DWT->CYCCNT - t0) < DLY_CYCLES) {
    }
}

/* ---------------- 位操作 ---------------- */
static void i2c_start(void)
{
    SDA_HI();
    dly();
    SCL_HI();
    dly();
    SDA_LO();
    dly();
    SCL_LO();
    dly();
}

static void i2c_stop(void)
{
    SDA_LO();
    dly();
    SCL_HI();
    dly();
    SDA_HI();
    dly();
}

static void i2c_wbit(int b)
{
    if (b != 0) {
        SDA_HI();
    } else {
        SDA_LO();
    }
    dly();
    SCL_HI();
    dly();
    SCL_LO();
    dly();
}

static int i2c_rbit(void)
{
    int v;
    SDA_HI();
    dly();
    SCL_HI();
    dly();
    v = SDA_IN() ? 1 : 0;
    SCL_LO();
    dly();
    return v;
}

/* 返回 1 表示收到 ACK */
static int i2c_wbyte(uint8_t b)
{
    int i;
    for (i = 7; i >= 0; i--) {
        i2c_wbit((b >> i) & 1);
    }
    return (i2c_rbit() == 0) ? 1 : 0;
}

static uint8_t i2c_rbyte(int ack)
{
    uint8_t b = 0u;
    int i;
    SDA_HI();
    for (i = 0; i < 8; i++) {
        b = (uint8_t)(b << 1);
        dly();
        SCL_HI();
        dly();
        if (SDA_IN()) {
            b |= 1u;
        }
        SCL_LO();
        dly();
    }
    if (ack != 0) {
        SDA_LO();
    } else {
        SDA_HI();
    }
    dly();
    SCL_HI();
    dly();
    SCL_LO();
    dly();
    SDA_HI();
    return b;
}

/* ---------------- 寄存器访问 ---------------- */
static int reg_write(uint8_t reg, uint8_t val)
{
    int ok;
    i2c_start();
    ok = i2c_wbyte((uint8_t)MPU_ADDR8);
    if (ok) { ok = i2c_wbyte(reg); }
    if (ok) { ok = i2c_wbyte(val); }
    i2c_stop();
    return ok ? 0 : -1;
}

static int reg_read(uint8_t reg, uint8_t *buf, int n)
{
    int ok, i;
    i2c_start();
    ok = i2c_wbyte((uint8_t)MPU_ADDR8);
    if (ok) { ok = i2c_wbyte(reg); }
    if (!ok) {
        i2c_stop();
        return -1;
    }
    i2c_start();                       /* repeated start */
    ok = i2c_wbyte((uint8_t)(MPU_ADDR8 | 1u));
    if (!ok) {
        i2c_stop();
        return -1;
    }
    for (i = 0; i < n; i++) {
        buf[i] = i2c_rbyte((i < (n - 1)) ? 1 : 0);
    }
    i2c_stop();
    return 0;
}

/* ---------------- 对外接口 ---------------- */
void MPU_BusInit(void)
{
    GPIO_InitTypeDef g;

    __HAL_RCC_GPIOB_CLK_ENABLE();

    /* 先置高再切成输出，避免切模式瞬间把总线拉低 */
    HAL_GPIO_WritePin(SCL_PORT, (uint16_t)(SCL_PIN | SDA_PIN), GPIO_PIN_SET);

    g.Pin = (uint32_t)(SCL_PIN | SDA_PIN);
    g.Mode = GPIO_MODE_OUTPUT_OD;
    g.Pull = GPIO_PULLUP;
    g.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
    g.Alternate = 0;
    HAL_GPIO_Init(SCL_PORT, &g);

    SCL_HI();
    SDA_HI();
    dly();
    i2c_bus_clear();
}

/* I2C 总线恢复：MCU 复位时传感器可能正卡在一次传输中间，把 SDA 拉低不放。
 * 送 9 个时钟让它把剩下的位发完，再补一个 STOP，总线才能回到空闲。 */
static void i2c_bus_clear(void)
{
    int i, t;

    SDA_HI();
    dly();
    for (i = 0; i < 9; i++) {
        SCL_LO();
        dly();
        SCL_HI();
        dly();
    }
    SDA_LO();
    dly();
    SCL_HI();
    dly();
    SDA_HI();
    dly();

    for (t = 0; t < 50 && (SDA_IN() == 0); t++) {
        dly();
    }
}

int MPU_Init(void)
{
    uint8_t id = 0u;
    int t, found = 0;

    for (t = 0; t < 5; t++) {
        i2c_bus_clear();
        if ((reg_read(0x75u, &id, 1) == 0) && ((id == 0x68u) || (id == 0x70u))) {
            found = 1;
            break;
        }
        HAL_Delay(5);
    }
    s_id = id;
    if (found == 0) {
        if (id == 0x00u || id == 0xFFu) {
            return 1;                  /* 总线上没设备 / 被拉死 */
        }
        return 2;                      /* 不是 MPU6050 / MPU6500 */
    }

    (void)reg_write(0x6Bu, 0x80u);     /* PWR_MGMT_1: 复位 */
    HAL_Delay(100);
    (void)reg_write(0x6Bu, 0x01u);     /* 时钟源 PLL(gyro X) */
    HAL_Delay(10);
    (void)reg_write(0x6Cu, 0x00u);     /* 两个传感器都不休眠 */
    (void)reg_write(0x1Au, 0x03u);     /* DLPF 44 Hz */
    (void)reg_write(0x19u, 0x09u);     /* 1kHz/(1+9) = 100 Hz 输出 */
    (void)reg_write(0x1Bu, 0x08u);     /* 陀螺 ±500 dps */
    (void)reg_write(0x1Cu, 0x10u);     /* 加速度 ±8 g */
    HAL_Delay(10);

    /* 回读校验：写不进去的话量程就是错的，数据会整体差 4 倍 */
    (void)reg_read(0x1Bu, &MPU_GyroCfg, 1);
    (void)reg_read(0x1Cu, &MPU_AccelCfg, 1);
    if (MPU_AccelCfg != 0x10u) {       /* 再试一次 */
        (void)reg_write(0x1Cu, 0x10u);
        HAL_Delay(5);
        (void)reg_read(0x1Cu, &MPU_AccelCfg, 1);
    }
    if (MPU_GyroCfg != 0x08u) {
        (void)reg_write(0x1Bu, 0x08u);
        HAL_Delay(5);
        (void)reg_read(0x1Bu, &MPU_GyroCfg, 1);
    }
    return 0;
}

int MPU_ReadRaw(MPU_Raw *r)
{
    uint8_t b[14];

    if (r == 0) {
        return -1;
    }
    if (reg_read(0x3Bu, b, 14) != 0) {
        return -1;
    }

    r->ax = (int16_t)(((uint16_t)b[0] << 8) | b[1]);
    r->ay = (int16_t)(((uint16_t)b[2] << 8) | b[3]);
    r->az = (int16_t)(((uint16_t)b[4] << 8) | b[5]);
    /* b[6..7] = 温度 */
    r->gx = (int16_t)(((uint16_t)b[8] << 8) | b[9]);
    r->gy = (int16_t)(((uint16_t)b[10] << 8) | b[11]);
    r->gz = (int16_t)(((uint16_t)b[12] << 8) | b[13]);
    return 0;
}

uint8_t MPU_WhoAmI(void)
{
    return s_id;
}
