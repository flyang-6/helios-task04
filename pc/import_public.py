"""把公开数据集转成本仓库的 CSV 格式（物理量格式：t,ax,ay,az,gx,gy,gz）。

支持 **MotionSense**（最贴合本任务：24 人、50 Hz、六轴、含走/跑/站/坐）：
    https://github.com/mmalekzadeh/motion-sense

数据实体是 **一个 zip**（约 70 MB），不是散装目录：
    data/A_DeviceMotion_data.zip
    解压后：A_DeviceMotion_data/<act>_<trial>/sub_<id>.csv
    CSV 列：[索引] attitude(3) gravity(3) rotationRate(3) userAcceleration(3)
    单位 ：gravity / userAcceleration = g；rotationRate = rad/s；采样 50 Hz

--src 可以直接给 **zip 文件**（推荐，免解压），也可以给解压后的目录。

映射（6 类 -> 本项目 3 类）：
    wlk / jog / sit / std  ->  walk / run / still / still
    dws / ups              ->  丢弃（上下楼，不在本任务范围内）

用法：
    python pc/import_public.py --src A_DeviceMotion_data.zip --out data_motion
    python pc/train.py --data data_motion --out out_motion
"""

import argparse
import io
import os
import zipfile

import numpy as np

RAD2DEG = 57.29577951308232
FS_IN = 50.0     # MotionSense 采样率
ACT2LABEL = {"wlk": "walk", "jog": "run", "sit": "still", "std": "still"}


# --------------------------------------------------------------------------
def parse_motionsense(d):
    """13 列（带索引）或 12 列 -> (acc_g, gyro_dps)"""
    if d.ndim != 2:
        raise ValueError("不是二维数据")
    if d.shape[1] == 13:
        g, w, ua = d[:, 4:7], d[:, 7:10], d[:, 10:13]
    elif d.shape[1] == 12:
        g, w, ua = d[:, 3:6], d[:, 6:9], d[:, 9:12]
    else:
        raise ValueError(f"列数 {d.shape[1]}，不符合 MotionSense 格式（应为 12 或 13）")
    acc = (g + ua).astype(np.float32)
    gyro = (w * RAD2DEG).astype(np.float32)
    return acc, gyro


def read_zip_csv(zf, name):
    with zf.open(name) as raw:
        d = np.loadtxt(io.TextIOWrapper(raw, encoding="utf-8", errors="ignore"),
                       delimiter=",", skiprows=1, ndmin=2)
    return parse_motionsense(d)


def read_dir_csv(path):
    d = np.loadtxt(path, delimiter=",", skiprows=1, ndmin=2)
    return parse_motionsense(d)


def list_entries(src):
    """返回 [(act_dir, stem, reader)]，zip 和目录两种来源统一处理。"""
    out = []
    if os.path.isfile(src) and src.lower().endswith(".zip"):
        zf = zipfile.ZipFile(src)
        for n in sorted(zf.namelist()):
            base = n.split("/")[-1]
            parts = n.split("/")
            if len(parts) < 3 or not base.startswith("sub_") or not base.endswith(".csv"):
                continue
            act_dir = parts[-2]
            out.append((act_dir, base[:-4], (lambda n=n: read_zip_csv(zf, n))))
        return out

    # 目录：允许 src 本身是 data/，也允许是解压出来的 A_DeviceMotion_data/
    roots = []
    for base in (src, os.path.join(src, "data")):
        p = os.path.join(base, "A_DeviceMotion_data")
        if os.path.isdir(p):
            roots.append(p)
    if not roots and os.path.basename(os.path.normpath(src)) == "A_DeviceMotion_data":
        roots.append(src)
    if not roots:
        raise SystemExit(
            f"没找到 A_DeviceMotion_data：{src}\n"
            "  既不是 zip，也没有解压？直接给 zip 路径最省事：\n"
            "  python pc/import_public.py --src A_DeviceMotion_data.zip --out data_motion"
        )

    root = roots[0]
    for act_dir in sorted(os.listdir(root)):
        d = os.path.join(root, act_dir)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if f.startswith("sub_") and f.endswith(".csv"):
                p = os.path.join(d, f)
                out.append((act_dir, f[:-4], (lambda p=p: read_dir_csv(p))))
    return out


def resample(sig, fs_in, fs_out):
    """线性插值升采样。50 -> 100 Hz 只是把波形补密，不引入新的频谱成分。"""
    n_in = sig.shape[0]
    if n_in < 2:
        return sig
    t_in = np.arange(n_in) / fs_in
    n_out = int(round(t_in[-1] * fs_out)) + 1
    t_out = np.arange(n_out) / fs_out
    out = np.empty((n_out, sig.shape[1]), dtype=np.float32)
    for c in range(sig.shape[1]):
        out[:, c] = np.interp(t_out, t_in, sig[:, c])
    return out


def write_csv(path, sig, fs):
    t = np.arange(sig.shape[0]) / fs
    np.savetxt(path, np.column_stack([t, sig]), delimiter=",", fmt="%.6g",
               header="t,ax,ay,az,gx,gy,gz", comments="")


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True,
                    help="A_DeviceMotion_data.zip 的路径，或解压后的目录")
    ap.add_argument("--out", default="data_motion")
    ap.add_argument("--fs-out", type=float, default=100.0)
    ap.add_argument("--max-per-class", type=int, default=0,
                    help="每类最多导入几个文件（0 = 不限；调试时设 4 更快）")
    args = ap.parse_args()

    entries = list_entries(args.src)
    print(f"[import] 找到 {len(entries)} 个 trial 文件")

    counts = {k: 0 for k in ("still", "walk", "run")}
    secs = {k: 0.0 for k in counts}
    skipped = 0

    for act_dir, stem, reader in entries:
        act = act_dir.split("_")[0].lower()
        label = ACT2LABEL.get(act)
        if label is None:
            skipped += 1
            continue
        if args.max_per_class and counts[label] >= args.max_per_class:
            continue

        try:
            acc, gyr = reader()
        except Exception as e:                       # noqa: BLE001
            print(f"   [skip] {act_dir}/{stem}: {e}")
            continue
        if acc.shape[0] < 100:                       # 少于 2 s 的碎片丢掉
            continue

        acc = resample(acc, FS_IN, args.fs_out)
        gyr = resample(gyr, FS_IN, args.fs_out)
        sig = np.hstack([acc, gyr])

        outdir = os.path.join(args.out, label)
        os.makedirs(outdir, exist_ok=True)
        name = f"{label}_{act_dir}_{stem}.csv"
        write_csv(os.path.join(outdir, name), sig, args.fs_out)
        counts[label] += 1
        secs[label] += sig.shape[0] / args.fs_out

    print("\n[import] 汇总")
    for k in ("still", "walk", "run"):
        print(f"   {k:6s} {counts[k]:3d} 个文件  {secs[k]/60:7.1f} min")
    print(f"[import] 跳过（dws/ups 等）{skipped} 个")

    if min(counts.values()) == 0:
        raise SystemExit("有一类没导进来，检查 zip 是否完整")
    print(f"\n[import] 输出到 {args.out}/<label>/*.csv，接着跑：")
    print(f"   python pc/train.py --data {args.out} --out out_public")
    print(f"   python pc/export_c.py --npz out_public/quant.npz")


if __name__ == "__main__":
    main()
