/* 自写 int8 定点算子（全连接 + ReLU + float softmax）。
 *
 * 与 pc/train.py 的 int8_forward() 逐位一致：
 *   acc = sum(w*x) + bias_q                 (int32)
 *   y   = (acc * mult + (1<<30)) >> 31      (int64 中间量，定点重缩放)
 *   y   = max(y, 0) -> clamp(-128, 127)
 * zero_point 全为 0（对称量化），不需要零点偏移。
 */

#include "nn.h"

#include <math.h>
#include <stddef.h>

#include "main.h"   /* DWT / SystemCoreClock */

#define MAX2(a, b) ((a) > (b) ? (a) : (b))
#define NN_ACT_MAX MAX2(MAX2(NN_IN, NN_L0), MAX2(NN_L1, NN_L2))

static int8_t s_a[NN_ACT_MAX];
static int8_t s_b[NN_ACT_MAX];

static int32_t q_round(float v)
{
    return (int32_t)((v >= 0.0f) ? (v + 0.5f) : (v - 0.5f));
}

static void fc(const int8_t *w, const int32_t *b, const int32_t *mult,
               int in, int out, const int8_t *x, int8_t *y, int relu)
{
    int o, i;

    for (o = 0; o < out; o++) {
        const int8_t *row = w + (size_t)o * (size_t)in;
        int32_t acc = b[o];
        int32_t v;

        for (i = 0; i < in; i++) {
            acc += (int32_t)row[i] * (int32_t)x[i];
        }
        v = (int32_t)(((int64_t)acc * (int64_t)mult[o] + (1LL << 30)) >> 31);
        if (relu != 0 && v < 0) {
            v = 0;
        }
        if (v > 127) { v = 127; }
        if (v < -128) { v = -128; }
        y[o] = (int8_t)v;
    }
}

int NN_Run(const float feat[NN_IN], float prob[NN_NCLASS], uint32_t *cycles)
{
    int8_t x[NN_ACT_MAX];
    float z[NN_NCLASS];
    float mx, sum;
    int i, k, best;
    uint32_t t0 = 0u;

    if (cycles != NULL) {
        t0 = DWT->CYCCNT;
    }

    for (i = 0; i < NN_IN; i++) {
        float sc = (NN_FEAT_SCALE[i] > 0.0f) ? NN_FEAT_SCALE[i] : 1.0f;
        float xn = (feat[i] - NN_FEAT_MEAN[i]) / sc;
        int32_t q = q_round(xn / NN_S_IN);
        if (q > 127) { q = 127; }
        if (q < -128) { q = -128; }
        x[i] = (int8_t)q;
    }

    fc(NN_W0, NN_B0, NN_M0, NN_IN, NN_L0, x, s_a, 1);
    fc(NN_W1, NN_B1, NN_M1, NN_L0, NN_L1, s_a, s_b, 1);
    fc(NN_W2, NN_B2, NN_M2, NN_L1, NN_L2, s_b, s_a, 0);

    for (k = 0; k < NN_NCLASS; k++) {
        z[k] = (float)s_a[k] * NN_S2;
    }
    best = 0;
    for (k = 1; k < NN_NCLASS; k++) {
        if (z[k] > z[best]) {
            best = k;
        }
    }

    mx = z[best];
    sum = 0.0f;
    for (k = 0; k < NN_NCLASS; k++) {
        float e = expf(z[k] - mx);
        z[k] = e;
        sum += e;
    }
    if (sum <= 0.0f) {
        sum = 1.0f;
    }
    for (k = 0; k < NN_NCLASS; k++) {
        prob[k] = z[k] / sum;
    }

    if (cycles != NULL) {
        *cycles = DWT->CYCCNT - t0;
    }
    return best;
}

uint32_t NN_StaticRamBytes(void)
{
    return (uint32_t)(2 * NN_ACT_MAX);
}
