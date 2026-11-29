"""生成**合成**数据，只为验证"特征 -> 训练 -> 量化 -> 导出 -> 编译"这条链路通不通。

  !! 合成数据不能用于提交 !!  它没有真实步态，训练出来的模型只对合成波形有效。

用法：
    python pc/make_synth.py --out data_synth
    python pc/train.py --data data_synth --out out_synth
    python pc/export_c.py --npz out_synth/quant.npz     # 覆盖固件权重（跑通后可再用真数据覆盖回来）

三类各生成 3 个 180 s 文件，100 Hz，固定握持角度（模拟手持）。
"""

import argparse
import os

import numpy as np

from config import FS


def rot(deg_xyz):
    rx, ry, rz = np.deg2rad(deg_xyz)
    cx, sx, cy, sy, cz, sz = np.cos(rx), np.sin(rx), np.cos(ry), np.sin(ry), np.cos(rz), np.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def gen(kind, dur, rng):
    n = int(dur * FS)
    t = np.arange(n) / FS
    g_dir = rot([18.0, -12.0, 5.0]) @ np.array([0.0, 0.0, 1.0])   # 固定握持角度

    if kind == "still":
        acc = np.tile(g_dir, (n, 1)) + rng.normal(0, 0.012, (n, 3))
        gyr = rng.normal(0, 1.5, (n, 3))
    elif kind == "walk":
        f = 1.8 + rng.normal(0, 0.06)
        ph = rng.uniform(0, 2 * np.pi)
        body = np.stack([
            0.18 * np.sin(2 * np.pi * f * t + ph) + 0.05 * np.sin(4 * np.pi * f * t),
            0.12 * np.sin(2 * np.pi * f * t + ph + 1.1),
            0.45 * np.sin(2 * np.pi * f * t + ph + 0.4) + 0.10 * np.sin(4 * np.pi * f * t + 0.7),
        ], axis=1)
        acc = g_dir + body + rng.normal(0, 0.02, (n, 3))
        gyr = np.stack([
            35 * np.sin(2 * np.pi * f * t + ph),
            20 * np.sin(2 * np.pi * f * t + ph + 2.0),
            15 * np.sin(2 * np.pi * f * t + ph + 0.6),
        ], axis=1) + rng.normal(0, 3, (n, 3))
    elif kind == "run":
        f = 2.9 + rng.normal(0, 0.1)
        ph = rng.uniform(0, 2 * np.pi)
        body = np.stack([
            0.55 * np.sin(2 * np.pi * f * t + ph) + 0.18 * np.sin(4 * np.pi * f * t),
            0.35 * np.sin(2 * np.pi * f * t + ph + 1.0),
            1.25 * np.sin(2 * np.pi * f * t + ph + 0.3) + 0.35 * np.sin(4 * np.pi * f * t + 0.9),
        ], axis=1)
        acc = g_dir + body + rng.normal(0, 0.06, (n, 3))
        gyr = np.stack([
            120 * np.sin(2 * np.pi * f * t + ph),
            70 * np.sin(2 * np.pi * f * t + ph + 1.8),
            55 * np.sin(2 * np.pi * f * t + ph + 0.5),
        ], axis=1) + rng.normal(0, 10, (n, 3))
    else:
        raise ValueError(kind)

    return np.hstack([acc.astype(np.float32), gyr.astype(np.float32)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data_synth")
    ap.add_argument("--files", type=int, default=3, help="每类文件数")
    ap.add_argument("--seconds", type=float, default=180.0)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    for kind in ("still", "walk", "run"):
        d = os.path.join(args.out, kind)
        os.makedirs(d, exist_ok=True)
        for i in range(args.files):
            sig = gen(kind, args.seconds, rng)
            t = np.arange(sig.shape[0]) / FS
            path = os.path.join(d, f"{kind}_{i}.csv")
            np.savetxt(path, np.column_stack([t, sig]), delimiter=",", fmt="%.6g",
                       header="t,ax,ay,az,gx,gy,gz", comments="")
            print(f"[synth] {path}  {sig.shape[0]} 行")

    print(f"\n[synth] 完成：{args.out}（仅用于链路自检，别拿去提交）")
    print(f"   python pc/train.py --data {args.out} --out out_synth")


if __name__ == "__main__":
    main()
