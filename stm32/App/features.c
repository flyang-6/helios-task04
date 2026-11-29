/* 39 维时域特征，逐项对应 pc/features.py 的 window_features()。
 * 先均值、再两遍算方差，与 numpy 的 std 定义一致，保证 PC 与板上结果可比。
 */

#include "features.h"

#include <math.h>
#include <string.h>

#define NCH 6

#if defined(__STDC_VERSION__) && (__STDC_VERSION__ >= 201112L)
_Static_assert((FEAT_WIN % FEAT_STEP) == 0, "FEAT_WIN 必须是 FEAT_STEP 的整数倍");
_Static_assert(FEAT_N == (NCH * 6 + 3), "特征数必须与 PC 端一致");
#endif

static float s_win[FEAT_WIN * NCH];    /* 线性窗口，满窗后整段左移 FEAT_STEP */
static float s_pend[FEAT_STEP * NCH];
static int s_n = 0;
static int s_np = 0;
static float s_feat[FEAT_N];

static void compute(void)
{
    const float inv = 1.0f / (float)FEAT_WIN;
    int c, i;

    for (c = 0; c < NCH; c++) {
        float sum = 0.0f;
        float sumsq = 0.0f;
        float mn = 1e30f;
        float mx = -1e30f;
        float mean, var = 0.0f, mad = 0.0f, prev;
        float *f = &s_feat[c * 6];

        for (i = 0; i < FEAT_WIN; i++) {
            float x = s_win[i * NCH + c];
            sum += x;
            sumsq += x * x;
            if (x < mn) { mn = x; }
            if (x > mx) { mx = x; }
        }
        mean = sum * inv;

        prev = s_win[c];
        for (i = 0; i < FEAT_WIN; i++) {
            float x = s_win[i * NCH + c];
            float d = x - mean;
            var += d * d;
            if (i > 0) {
                mad += fabsf(x - prev);
            }
            prev = x;
        }
        var *= inv;
        mad /= (float)(FEAT_WIN - 1);
        if (var < 0.0f) { var = 0.0f; }

        f[0] = mean;
        f[1] = sqrtf(var);
        f[2] = mn;
        f[3] = mx;
        f[4] = sqrtf(sumsq * inv);
        f[5] = mad;
    }

    {
        float am_sum = 0.0f, am_mean, am_var = 0.0f, am_max = 0.0f;
        for (i = 0; i < FEAT_WIN; i++) {
            float ax = s_win[i * NCH + 0];
            float ay = s_win[i * NCH + 1];
            float az = s_win[i * NCH + 2];
            float m = sqrtf(ax * ax + ay * ay + az * az);
            am_sum += m;
            if (m > am_max) { am_max = m; }
        }
        am_mean = am_sum * inv;
        for (i = 0; i < FEAT_WIN; i++) {
            float ax = s_win[i * NCH + 0];
            float ay = s_win[i * NCH + 1];
            float az = s_win[i * NCH + 2];
            float m = sqrtf(ax * ax + ay * ay + az * az);
            float d = m - am_mean;
            am_var += d * d;
        }
        am_var *= inv;
        if (am_var < 0.0f) { am_var = 0.0f; }

        s_feat[36] = am_mean;
        s_feat[37] = sqrtf(am_var);
        s_feat[38] = am_max;
    }
}

int FEAT_Push(const float v[6])
{
    memcpy(&s_pend[s_np * NCH], v, NCH * sizeof(float));
    s_np++;
    if (s_np < FEAT_STEP) {
        return 0;
    }

    if (s_n < FEAT_WIN) {
        memcpy(&s_win[s_n * NCH], s_pend, FEAT_STEP * NCH * sizeof(float));
        s_n += FEAT_STEP;
    } else {
        memmove(s_win, s_win + FEAT_STEP * NCH,
                (FEAT_WIN - FEAT_STEP) * NCH * sizeof(float));
        memcpy(&s_win[(FEAT_WIN - FEAT_STEP) * NCH], s_pend,
               FEAT_STEP * NCH * sizeof(float));
    }
    s_np = 0;

    if (s_n == FEAT_WIN) {
        compute();
        return 1;
    }
    return 0;
}

void FEAT_Get(float out[FEAT_N])
{
    memcpy(out, s_feat, sizeof(s_feat));
}

void FEAT_Reset(void)
{
    memset(s_win, 0, sizeof(s_win));
    memset(s_pend, 0, sizeof(s_pend));
    memset(s_feat, 0, sizeof(s_feat));
    s_n = 0;
    s_np = 0;
}
