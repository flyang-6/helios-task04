/* 由 pc/export_c.py 生成，请勿手改。
 * 网络：39-32-16-3 全连接，int8 对称量化（权重 per-channel，激活 per-tensor）
 * 布局：权重按行主序展开，w[o * IN + i]
 */
#ifndef MODEL_PARAMS_H
#define MODEL_PARAMS_H

#include <stdint.h>

#define NN_IN     39
#define NN_L0     32
#define NN_L1     16
#define NN_L2     3
#define NN_NCLASS 3

extern const int8_t  NN_W0[NN_L0 * NN_IN];
extern const int32_t NN_B0[NN_L0];
extern const int32_t NN_M0[NN_L0];

extern const int8_t  NN_W1[NN_L1 * NN_L0];
extern const int32_t NN_B1[NN_L1];
extern const int32_t NN_M1[NN_L1];

extern const int8_t  NN_W2[NN_L2 * NN_L1];
extern const int32_t NN_B2[NN_L2];
extern const int32_t NN_M2[NN_L2];

/* 输入/各层激活的量化 scale（zero_point 均为 0） */
extern const float NN_S_IN;
extern const float NN_S0;
extern const float NN_S1;
extern const float NN_S2;

/* 特征标准化参数：xn = (x - mean) / scale，然后 q = round(xn / NN_S_IN) */
extern const float NN_FEAT_MEAN[NN_IN];
extern const float NN_FEAT_SCALE[NN_IN];

extern const char *const NN_LABELS[NN_NCLASS];

#endif /* MODEL_PARAMS_H */
