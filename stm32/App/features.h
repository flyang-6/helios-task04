#ifndef FEATURES_H
#define FEATURES_H

/* 与 pc/config.py 保持一致，改一处必须两边同步 */
#define FEAT_WIN   200   /* 2.0 s @ 100 Hz */
#define FEAT_STEP  50    /* 0.5 s @ 100 Hz */
#define FEAT_N     39    /* 6 通道 x 6 特征 + 合加速度 3 特征 */

/* 压入一个样本（单位 g / dps）。凑满一个步长并算完特征时返回 1。 */
int FEAT_Push(const float v[6]);

/* 取最近一次算好的特征（FEAT_N 维） */
void FEAT_Get(float out[FEAT_N]);

void FEAT_Reset(void);

#endif /* FEATURES_H */
