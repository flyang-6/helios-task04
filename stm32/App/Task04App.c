/* 任务04：Embedded AI —— 手持 MPU6050 的人体运动状态识别（静止/走路/跑步）
 *
 * 裸机流程：TIM6 100 Hz 置标志 -> Task04_Loop 采样 -> 2 s 滑窗 -> 每 0.5 s 推理一次
 *
 * 串口同时输出两种行（都 @115200）：
 *   $D,<ms>,<ax>,<ay>,<az>,<gx>,<gy>,<gz>      原始值，100 Hz，采集用
 *   $P,<ms>,<cls>,<name>,<p0>,<p1>,<p2>,<us>   推理结果，2 Hz，演示用
 * 采集脚本只认 $D，演示脚本只认 $P，互不干扰。
 */

#include "Task04App.h"

#include <stdio.h>
#include <string.h>

#include "main.h"
#include "features.h"
#include "mpu6050.h"
#include "nn.h"

extern UART_HandleTypeDef huart1;

/* ±8 g -> 4096 LSB/g；±500 dps -> 65.5 LSB/dps（理由见 pc/config.py） */
#define ACC_LSB 4096.0f
#define GYR_LSB 65.5f

static volatile uint32_t s_tick = 0u;
static uint32_t s_n_sample = 0u;
static uint32_t s_n_err = 0u;

/* 供 SWD 上位机读取的推理结果（串口不可用时靠它观察输出） */
volatile int32_t  g_t04_cls = -1;
volatile float    g_t04_prob[3] = {0.0f, 0.0f, 0.0f};
volatile uint32_t g_t04_lat_us = 0u;
volatile uint32_t g_t04_win = 0u;   /* 已完成的推理次数 */

static void tx(const char *s)
{
    HAL_UART_Transmit(&huart1, (uint8_t *)s, (uint16_t)strlen(s), 100);
}

void Task04_Init(void)
{
    char line[128];
    int st;

    /* DWT：软件 I2C 延时 + 推理计时 */
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0u;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;

    FEAT_Reset();
    MPU_BusInit();
    st = MPU_Init();

    (void)snprintf(line, sizeof(line),
                   "#BOOT,task04,mpu=0x%02X,st=%d,ac=0x%02X,gc=0x%02X,fs=100,win=%d,step=%d,act_ram=%lu\r\n",
                   (unsigned)MPU_WhoAmI(), st,
                   (unsigned)MPU_AccelCfg, (unsigned)MPU_GyroCfg,
                   (int)FEAT_WIN, (int)FEAT_STEP,
                   (unsigned long)NN_StaticRamBytes());
    tx(line);
    tx("#PRED,t_ms,cls,name,p_still,p_walk,p_run,lat_us\r\n");
}

void Task04_OnTick(void)
{
    s_tick++;
}

void Task04_Loop(void)
{
    static char line[128];
    MPU_Raw r;
    float v[6];
    float feat[FEAT_N];
    float prob[NN_NCLASS];
    uint32_t cyc;
    uint32_t us;
    int cls;

    if (s_tick == 0u) {
        return;
    }
    s_tick = 0u;

    if (MPU_ReadRaw(&r) != 0) {
        s_n_err++;
        return;
    }
    s_n_sample++;

    v[0] = (float)r.ax / ACC_LSB;
    v[1] = (float)r.ay / ACC_LSB;
    v[2] = (float)r.az / ACC_LSB;
    v[3] = (float)r.gx / GYR_LSB;
    v[4] = (float)r.gy / GYR_LSB;
    v[5] = (float)r.gz / GYR_LSB;

    (void)snprintf(line, sizeof(line), "$D,%lu,%d,%d,%d,%d,%d,%d\r\n",
                   (unsigned long)HAL_GetTick(),
                   (int)r.ax, (int)r.ay, (int)r.az,
                   (int)r.gx, (int)r.gy, (int)r.gz);
    tx(line);

    if (FEAT_Push(v) == 0) {
        return;
    }

    FEAT_Get(feat);
    cyc = 0u;
    cls = NN_Run(feat, prob, &cyc);
    us = (uint32_t)(((uint64_t)cyc * 1000000ULL) / (uint64_t)SystemCoreClock);

    g_t04_cls = cls;
    g_t04_prob[0] = prob[0];
    g_t04_prob[1] = prob[1];
    g_t04_prob[2] = prob[2];
    g_t04_lat_us = us;
    g_t04_win++;

    (void)snprintf(line, sizeof(line), "$P,%lu,%d,%s,%d,%d,%d,%lu\r\n",
                   (unsigned long)HAL_GetTick(), cls, NN_LABELS[cls],
                   (int)(prob[0] * 1000.0f + 0.5f),
                   (int)(prob[1] * 1000.0f + 0.5f),
                   (int)(prob[2] * 1000.0f + 0.5f),
                   (unsigned long)us);
    tx(line);
}
