#ifndef NN_H
#define NN_H

#include <stdint.h>

#include "model_params.h"

/* 定点推理：输入 39 维原始特征，输出各类概率。
 * cycles 非空时返回本次推理的 DWT 周期数。返回 argmax 类别。 */
int NN_Run(const float feat[NN_IN], float prob[NN_NCLASS], uint32_t *cycles);

/* 激活缓冲占用（双缓冲，字节） */
uint32_t NN_StaticRamBytes(void);

#endif /* NN_H */
