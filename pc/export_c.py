"""把 out/quant.npz 转成固件可直接编译的 C 代码。

用法（仓库根目录）：
    python pc/export_c.py

生成：
    firmware/Core/Inc/model_params.h
    firmware/Core/Src/model_params.c
"""

import argparse
import os

import numpy as np

from config import FW_DIR, LABELS


def c_array(ctype, name, arr, per_line=16):
    flat = np.asarray(arr).reshape(-1)
    body = []
    for i in range(0, flat.size, per_line):
        chunk = flat[i:i + per_line]
        if ctype == "float":
            items = ", ".join(f"{float(v):.9g}f" for v in chunk)
        else:
            items = ", ".join(str(int(v)) for v in chunk)
        body.append("    " + items + ",")
    return (f"const {ctype} {name}[{flat.size}] = {{\n" + "\n".join(body) + "\n};\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--npz", default=os.path.join("out", "quant.npz"))
    ap.add_argument("--fw", default=os.path.join("stm32", "App"),
                    help="输出目录（默认直接写进固件工程的 App/）")
    args = ap.parse_args()

    if not os.path.exists(args.npz):
        raise SystemExit(f"找不到 {args.npz}，先跑 python pc/train.py")

    z = np.load(args.npz)
    w0, b0, m0 = z["w0"], z["b0"], z["m0"]
    w1, b1, m1 = z["w1"], z["b1"], z["m1"]
    w2, b2, m2 = z["w2"], z["b2"], z["m2"]
    s = z["act_scales"].astype(np.float32)
    feat_mean = z["feat_mean"].astype(np.float32)
    feat_scale = z["feat_scale"].astype(np.float32)

    n_in, l0 = int(w0.shape[1]), int(w0.shape[0])
    l1, l2 = int(w1.shape[0]), int(w2.shape[0])
    assert w1.shape[1] == l0, "层形状不连续"
    assert w2.shape[1] == l1, "层形状不连续"
    assert l2 == len(LABELS), "输出维度与标签数不一致"
    assert feat_mean.size == n_in

    inc = args.fw
    src = args.fw
    os.makedirs(inc, exist_ok=True)
    os.makedirs(src, exist_ok=True)

    header = f"""/* 由 pc/export_c.py 生成，请勿手改。
 * 网络：{n_in}-{l0}-{l1}-{l2} 全连接，int8 对称量化（权重 per-channel，激活 per-tensor）
 * 布局：权重按行主序展开，w[o * IN + i]
 */
#ifndef MODEL_PARAMS_H
#define MODEL_PARAMS_H

#include <stdint.h>

#define NN_IN     {n_in}
#define NN_L0     {l0}
#define NN_L1     {l1}
#define NN_L2     {l2}
#define NN_NCLASS {l2}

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
"""

    parts = [
        '#include "model_params.h"\n',
        "/* ---- layer 0 ---- */\n",
        c_array("int8_t", "NN_W0", w0),
        c_array("int32_t", "NN_B0", b0),
        c_array("int32_t", "NN_M0", m0),
        "\n/* ---- layer 1 ---- */\n",
        c_array("int8_t", "NN_W1", w1),
        c_array("int32_t", "NN_B1", b1),
        c_array("int32_t", "NN_M1", m1),
        "\n/* ---- layer 2 ---- */\n",
        c_array("int8_t", "NN_W2", w2),
        c_array("int32_t", "NN_B2", b2),
        c_array("int32_t", "NN_M2", m2),
        "\n/* ---- quantization params ---- */\n",
        f"const float NN_S_IN = {float(s[0]):.9g}f;\n",
        f"const float NN_S0 = {float(s[1]):.9g}f;\n",
        f"const float NN_S1 = {float(s[2]):.9g}f;\n",
        f"const float NN_S2 = {float(s[3]):.9g}f;\n",
        "\n",
        c_array("float", "NN_FEAT_MEAN", feat_mean),
        c_array("float", "NN_FEAT_SCALE", feat_scale),
        "\nconst char *const NN_LABELS[NN_NCLASS] = {"
        + ", ".join(f'"{n}"' for n in LABELS) + "};\n",
    ]

    with open(os.path.join(inc, "model_params.h"), "w", encoding="utf-8", newline="\n") as f:
        f.write(header)
    with open(os.path.join(src, "model_params.c"), "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(parts))

    wbytes = w0.size + w1.size + w2.size
    bbytes = (b0.size + b1.size + b2.size) * 4
    mbytes = (m0.size + m1.size + m2.size) * 4
    total = wbytes + bbytes + mbytes + 4 * 4 + feat_mean.size * 8
    print(f"[export] 网络 {n_in}-{l0}-{l1}-{l2}")
    print(f"[export] 权重 {wbytes} B, bias {bbytes} B, 重缩放系数 {mbytes} B")
    print(f"[export] 常数量化/归一化参数约 {total - wbytes - bbytes - mbytes} B")
    print(f"[export] Flash 合计约 {total} B")
    print(f"[export] 写入 {inc}\\model_params.h")
    print(f"[export] 写入 {src}\\model_params.c")


if __name__ == "__main__":
    main()
