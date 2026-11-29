"""特征提取与 CSV 读取。

**本文件与 firmware/Core/Src/features.c 逐项对应，改一处必须改另一处。**

特征（39 维）：
  对 6 个通道各取 6 个：mean, std(总体), min, max, rms, mad(相邻差绝对值的均值)
  再加合加速度模长 |a| 的 3 个：mean, std, max
"""

import numpy as np

from config import ACC_LSB, GYRO_LSB, LABELS, WIN, STEP


def window_features(w: np.ndarray) -> np.ndarray:
    """w: (WIN, 6) float，单位 g / dps -> (39,) float32"""
    x = np.asarray(w, dtype=np.float64)
    assert x.shape[0] == WIN and x.shape[1] == 6, f"窗口形状不对: {x.shape}"

    feats = []
    for c in range(6):
        col = x[:, c]
        feats.append(float(col.mean()))
        feats.append(float(col.std()))                 # ddof=0，总体标准差
        feats.append(float(col.min()))
        feats.append(float(col.max()))
        feats.append(float(np.sqrt((col * col).mean())))
        feats.append(float(np.abs(np.diff(col)).mean()))  # mad

    am = np.sqrt((x[:, 0:3] ** 2).sum(axis=1))
    feats.append(float(am.mean()))
    feats.append(float(am.std()))
    feats.append(float(am.max()))

    return np.asarray(feats, dtype=np.float32)


def iter_windows(sig: np.ndarray):
    """sig: (N, 6) -> 逐个 yield (起点, 窗口)"""
    n = sig.shape[0]
    for s in range(0, n - WIN + 1, STEP):
        yield s, sig[s:s + WIN]


def load_csv(path: str) -> np.ndarray:
    """读两种 CSV，返回 (N, 6) float32，单位 g / dps。

    1) 板子采集的原始值格式（collect.py 写）：表头 ms,ax,ay,az,gx,gy,gz，int16 原始码
    2) 物理量格式（import_public.py / make_synth.py 写）：表头 t,ax,ay,az,gx,gy,gz，已是 g/dps

    两种格式混用没有问题：读到的是同一个物理量，特征可比。
    """
    with open(path, "r", encoding="utf-8", errors="ignore") as fh:
        head = fh.readline().strip().lower().replace(" ", "")

    d = np.loadtxt(path, delimiter=",", skiprows=1, ndmin=2)
    if d.shape[1] < 7:
        raise ValueError(f"{path}: 列数不足 7，可能文件写坏了")

    sig = np.empty((d.shape[0], 6), dtype=np.float32)
    if head.startswith("ms,"):
        sig[:, 0:3] = d[:, 1:4] / ACC_LSB
        sig[:, 3:6] = d[:, 4:7] / GYRO_LSB
    elif head.startswith("t,"):
        sig[:, 0:6] = d[:, 1:7]
    else:
        raise ValueError(f"{path}: 表头不认识 -> {head!r}")
    return sig


def dataset_from_files(files):
    """把若干 CSV 变成 (X, y) 窗口数据集。"""
    X, y = [], []
    for path in files:
        label = path.replace("\\", "/").split("/")[-2]
        cls = LABELS.index(label)
        sig = load_csv(path)
        for _, w in iter_windows(sig):
            X.append(window_features(w))
            y.append(cls)
    if not X:
        raise SystemExit("没有生成任何窗口：检查 data/<label>/*.csv 是否足够长（≥2 s）")
    return np.asarray(X, dtype=np.float32), np.asarray(y, dtype=np.int64)
