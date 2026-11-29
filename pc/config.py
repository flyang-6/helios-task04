"""全局配置：采样率、窗口、特征、标签。

PC 端与固件端必须完全一致，改动时两边同步：
  pc/config.py        <->  firmware/Core/Inc/features.h, app.c
"""

# ---------------- 采样与滑窗 ----------------
FS = 100                 # 采样率 Hz
WIN = 200                # 窗口长度（样本），200 / 100 Hz = 2.0 s
STEP = 50                # 滑窗步长（样本），50 / 100 Hz = 0.5 s
assert WIN % STEP == 0, "固件端按 WIN % STEP == 0 实现（整段移位），不要破坏这个约束"

# ---------------- 量与量程 ----------------
# 量程取舍：手持跑步时合加速度经常超过 2 g、腕部角速度经常超过 250 dps，
# ±2 g / ±250 dps 会削顶（削顶后的波形等于把跑步特征磨平）。
# 因此用 ±8 g / ±500 dps：4096 LSB/g、65.5 LSB/dps。
ACC_LSB = 4096.0         # ±8 g
GYRO_LSB = 65.5          # ±500 dps

CHANNELS = ["ax", "ay", "az", "gx", "gy", "gz"]
N_CH = len(CHANNELS)

# ---------------- 标签 ----------------
LABELS = ["still", "walk", "run"]
LABEL_CN = {"still": "静止", "walk": "走路", "run": "跑步"}

# ---------------- 特征定义 ----------------
# 每个通道 6 个特征 + 合加速度模长 3 个特征
PER_CH = ["mean", "std", "min", "max", "rms", "mad"]
N_FEAT = N_CH * len(PER_CH) + 3   # 39


def feature_names():
    names = []
    for ch in CHANNELS:
        for k in PER_CH:
            names.append(f"{ch}_{k}")
    names += ["amag_mean", "amag_std", "amag_max"]
    return names


# ---------------- 路径（相对仓库根目录运行） ----------------
DATA_DIR = "data"
OUT_DIR = "out"
FW_DIR = "firmware"
