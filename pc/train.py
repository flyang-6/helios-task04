"""训练 + int8 量化 + 精度评估。**纯 numpy，不依赖 TensorFlow / PyTorch。**

为什么不用框架：这个网络只有 39-32-16-3（约 1.9 k 参数），numpy 手写前向+反向
三十行就够，训练几秒钟；换来的是"零安装风险"和"量化过程完全可控、可逐位复现"。

在仓库根目录运行：
    python pc/train.py                       # 用 data/
    python pc/train.py --data data_motion --out out_motion

产物（out/）：
    model.npz            浮点权重（归档用）
    quant.npz            int8 权重/偏置/重缩放系数 + 归一化参数 + 激活 scale
    metrics.json         所有指标（写文档直接抄）
    confusion_matrix.txt 混淆矩阵
    history.png          训练曲线（有 matplotlib 时才画）
"""

import argparse
import glob
import json
import os
import sys

import numpy as np

from config import DATA_DIR, LABELS, N_FEAT, OUT_DIR
from features import dataset_from_files

SEED = 0
INT32_MAX = 2 ** 31 - 1
INT32_MIN = -(2 ** 31)
SIZES = [N_FEAT, 32, 16, len(LABELS)]


# --------------------------------------------------------------------------
# 数据
# --------------------------------------------------------------------------
def list_files(data_dir):
    files = sorted(glob.glob(os.path.join(data_dir, "*", "*.csv")))
    if not files:
        sys.exit(f"没找到数据：{data_dir}/<label>/*.csv\n先跑 pc/collect.py 或 pc/import_public.py")
    keep = []
    for f in files:
        label = os.path.basename(os.path.dirname(f))
        if label in LABELS:
            keep.append(f)
        else:
            print(f"[warn] 忽略未知标签目录：{f}")
    return keep


def split_files(files, val_ratio, seed):
    """**按类别分层、再按文件**分组切分。

    不能按窗口随机切：相邻窗口重叠 75%，几乎重复，同一段运动会同时进训练集和验证集，
    验证准确率会虚高（常见 99%），上板立刻掉。也不能纯随机按文件切：文件少时
    可能某一类在验证集里一个都没有，所以要按类别分层。
    """
    rng = np.random.default_rng(seed)
    by_label = {}
    for f in files:
        by_label.setdefault(os.path.basename(os.path.dirname(f)), []).append(f)

    tr, va = [], []
    for label in sorted(by_label):
        fs = sorted(by_label[label])
        rng.shuffle(fs)
        if len(fs) >= 3:
            n_val = max(1, int(round(val_ratio * len(fs))))
        elif len(fs) == 2:
            n_val = 1
        else:
            n_val = 0
        va.extend(fs[:n_val])
        tr.extend(fs[n_val:])
    return tr, va


# --------------------------------------------------------------------------
# 模型
# --------------------------------------------------------------------------
def he_init(sizes, rng):
    W, b = [], []
    for i in range(len(sizes) - 1):
        W.append(rng.normal(0.0, np.sqrt(2.0 / sizes[i]), (sizes[i + 1], sizes[i])).astype(np.float32))
        b.append(np.zeros(sizes[i + 1], dtype=np.float32))
    return W, b


def forward(W, b, X):
    """返回每层激活（含输入），最后一层是 logits。"""
    acts = [X]
    h = X
    for i in range(len(W)):
        h = h @ W[i].T + b[i]
        if i < len(W) - 1:
            h = np.maximum(h, 0.0)
        acts.append(h)
    return acts


def softmax(z):
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def cross_entropy(logits, y):
    p = softmax(logits)
    return float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-9, None)).mean())


def backward(W, b, acts, y, sample_w):
    n = len(y)
    p = softmax(acts[-1])
    d = p.copy()
    d[np.arange(n), y] -= 1.0
    d *= (sample_w[:, None] / n)

    gW = [None] * len(W)
    gb = [None] * len(W)
    for i in range(len(W) - 1, -1, -1):
        gW[i] = d.T @ acts[i]
        gb[i] = d.sum(axis=0)
        if i > 0:
            d = (d @ W[i]) * (acts[i] > 0).astype(np.float32)
    return gW, gb


def fit(W, b, Xtr, ytr, Xva, yva, epochs, bs, lr, cw, seed, patience=30, verbose=True):
    rng = np.random.default_rng(seed + 1)
    n = len(Xtr)
    bs = max(8, min(bs, n))
    sw_all = np.array([cw[int(c)] for c in ytr], dtype=np.float32)

    mW = [np.zeros_like(w) for w in W]
    vW = [np.zeros_like(w) for w in W]
    mb = [np.zeros_like(x) for x in b]
    vb = [np.zeros_like(x) for x in b]
    step = 0

    hist = {"acc": [], "val_acc": [], "loss": [], "val_loss": []}
    best_acc = -1.0
    best = ([w.copy() for w in W], [x.copy() for x in b])
    best_ep = 0

    for ep in range(1, epochs + 1):
        idx = rng.permutation(n)
        for s in range(0, n, bs):
            bi = idx[s:s + bs]
            acts = forward(W, b, Xtr[bi])
            gW, gb = backward(W, b, acts, ytr[bi], sw_all[bi])
            step += 1
            for i in range(len(W)):
                mW[i] = 0.9 * mW[i] + 0.1 * gW[i]
                vW[i] = 0.999 * vW[i] + 0.001 * gW[i] ** 2
                mb[i] = 0.9 * mb[i] + 0.1 * gb[i]
                vb[i] = 0.999 * vb[i] + 0.001 * gb[i] ** 2
                mhat = mW[i] / (1 - 0.9 ** step)
                vhat = vW[i] / (1 - 0.999 ** step)
                W[i] -= (lr * mhat / (np.sqrt(vhat) + 1e-8)).astype(np.float32)
                mbh = mb[i] / (1 - 0.9 ** step)
                vbh = vb[i] / (1 - 0.999 ** step)
                b[i] -= (lr * mbh / (np.sqrt(vbh) + 1e-8)).astype(np.float32)

        logit_tr = forward(W, b, Xtr)[-1]
        logit_va = forward(W, b, Xva)[-1]
        tr_acc = float((logit_tr.argmax(axis=1) == ytr).mean())
        va_acc = float((logit_va.argmax(axis=1) == yva).mean())
        hist["acc"].append(tr_acc)
        hist["val_acc"].append(va_acc)
        hist["loss"].append(cross_entropy(logit_tr, ytr))
        hist["val_loss"].append(cross_entropy(logit_va, yva))

        if va_acc > best_acc + 1e-6:
            best_acc = va_acc
            best = ([w.copy() for w in W], [x.copy() for x in b])
            best_ep = ep

        if verbose and (ep == 1 or ep % 10 == 0):
            print(f"  ep{ep:3d}  loss={hist['loss'][-1]:.4f}  acc={tr_acc:.4f}  "
                  f"val_loss={hist['val_loss'][-1]:.4f}  val_acc={va_acc:.4f}")

        if ep - best_ep >= patience:
            if verbose:
                print(f"  早停：第 {ep} 轮，最优在 {best_ep} 轮（val_acc={best_acc:.4f}）")
            break

    return best[0], best[1], hist, best_ep


# --------------------------------------------------------------------------
# 量化：per-channel 权重 + per-tensor 激活，全对称，zero_point = 0
# --------------------------------------------------------------------------
def q_round(v):
    """与固件 q_round() 相同：四舍五入，.5 远离零。"""
    return np.where(v >= 0, np.floor(v + 0.5), np.ceil(v - 0.5))


def to_int8(x, scale):
    return np.clip(q_round(x / scale), -128, 127).astype(np.int8)


def quantize(Ws, Bs, acts):
    act_scales = [max(float(np.abs(a).max()), 1e-8) / 127.0 for a in acts]
    qws, bqs, mults = [], [], []
    for i, (W, bias) in enumerate(zip(Ws, Bs)):
        s_in, s_out = act_scales[i], act_scales[i + 1]
        sw = np.maximum(np.abs(W).max(axis=1), 1e-8) / 127.0
        qw = np.clip(q_round(W / sw[:, None]), -127, 127).astype(np.int8)
        bq = np.clip(q_round(bias / (s_in * sw)), INT32_MIN, INT32_MAX).astype(np.int32)
        mult = q_round((s_in * sw / s_out) * (2 ** 31))
        n_clip = int(((mult > INT32_MAX) | (mult < INT32_MIN)).sum())
        if n_clip:
            print(f"[warn] layer{i}: {n_clip} 个重缩放系数溢出 int32，已饱和（结果会偏）")
        mults.append(np.clip(mult, INT32_MIN, INT32_MAX).astype(np.int32))
        qws.append(qw)
        bqs.append(bq)
    return qws, bqs, mults, act_scales


def int8_forward(qws, bqs, mults, act_scales, X):
    """逐位复现固件 nn.c 的整数推理。"""
    n_layer = len(qws)
    h = to_int8(X, act_scales[0])
    for i in range(n_layer):
        acc = h.astype(np.int64) @ qws[i].T.astype(np.int64) + bqs[i].astype(np.int64)
        acc = np.clip(acc, INT32_MIN, INT32_MAX)
        v = (acc * mults[i].astype(np.int64) + (1 << 30)) >> 31
        v = np.clip(v, -128, 127)
        if i < n_layer - 1:
            v = np.maximum(v, 0)
        h = v.astype(np.int8)
    return h


def confusion(y_true, y_pred, k):
    cm = np.zeros((k, k), dtype=int)
    for t, p in zip(y_true, y_pred):
        cm[int(t), int(p)] += 1
    return cm


def per_class_recall(cm):
    out = {}
    for i, name in enumerate(LABELS):
        tot = cm[i].sum()
        out[name] = float(cm[i, i] / tot) if tot else 0.0
    return out


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=DATA_DIR)
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--epochs", type=int, default=300)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--val-ratio", type=float, default=0.25)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    files = list_files(args.data)
    print(f"[data] 文件 {len(files)} 个")
    tr_files, va_files = split_files(files, args.val_ratio, args.seed)
    if not va_files:
        sys.exit("文件太少，无法切出验证集：每类至少采 3 个文件")

    Xtr, ytr = dataset_from_files(tr_files)
    Xva, yva = dataset_from_files(va_files)
    print(f"[data] 训练窗口 {len(Xtr)}，验证窗口 {len(Xva)}，特征 {Xtr.shape[1]} 维")
    for k, name in enumerate(LABELS):
        a, c = int((ytr == k).sum()), int((yva == k).sum())
        print(f"   {name:6s} train={a:5d} val={c:5d}")
        if a == 0 or c == 0:
            sys.exit(f"标签 {name} 在训练/验证集里为空：每类至少采 3 个文件")

    # 标准化（用训练集统计量）
    mean = Xtr.mean(axis=0).astype(np.float32)
    scale = Xtr.std(axis=0).astype(np.float32)
    scale[scale < 1e-6] = 1.0
    Xtr_n = ((Xtr - mean) / scale).astype(np.float32)
    Xva_n = ((Xva - mean) / scale).astype(np.float32)

    counts = np.bincount(ytr, minlength=len(LABELS)).astype(np.float32)
    cw = {i: float(counts.sum() / (len(LABELS) * max(c, 1.0))) for i, c in enumerate(counts)}
    print(f"[train] 结构 {SIZES}，class_weight {cw}")

    W, b = he_init(SIZES, rng)
    W, b, hist, best_ep = fit(W, b, Xtr_n, ytr, Xva_n, yva,
                              args.epochs, args.batch, args.lr, cw, args.seed)

    # ---- 浮点评估 ----
    acts_tr = forward(W, b, Xtr_n)
    acts_va = forward(W, b, Xva_n)
    logits_f = acts_va[-1]
    pred_f = logits_f.argmax(axis=1)
    acc_f = float((pred_f == yva).mean())

    # ---- 量化 ----
    qws, bqs, mults, act_scales = quantize(W, b, acts_tr)
    logits_q = int8_forward(qws, bqs, mults, act_scales, Xva_n)
    logits_q_f = logits_q.astype(np.float32) * np.float32(act_scales[-1])
    pred_q = logits_q.argmax(axis=1)
    acc_q = float((pred_q == yva).mean())
    agree = float((pred_q == pred_f).mean())
    max_err = float(np.abs(logits_q_f - logits_f).max())
    mean_err = float(np.abs(logits_q_f - logits_f).mean())

    cm = confusion(yva, pred_q, len(LABELS))
    rec = per_class_recall(cm)

    # ---- 规模 ----
    n_params = int(sum(w.size for w in W) + sum(x.size for x in b))
    flash = int(sum(w.size for w in qws) + sum(x.size * 4 for x in bqs)
                + sum(m.size * 4 for m in mults) + 4 * len(act_scales))
    peak_ram = int(2 * max(W[0].shape[1], W[0].shape[0]))

    # ---- 落盘 ----
    np.savez(os.path.join(args.out, "model.npz"),
             W0=W[0], b0=b[0], W1=W[1], b1=b[1], W2=W[2], b2=b[2],
             sizes=np.asarray(SIZES, dtype=np.int32))
    np.savez(os.path.join(args.out, "quant.npz"),
             w0=qws[0], b0=bqs[0], m0=mults[0],
             w1=qws[1], b1=bqs[1], m1=mults[1],
             w2=qws[2], b2=bqs[2], m2=mults[2],
             act_scales=np.asarray(act_scales, dtype=np.float32),
             feat_mean=mean, feat_scale=scale)

    metrics = {
        "seed": args.seed,
        "arch": SIZES,
        "files_train": [os.path.basename(f) for f in tr_files],
        "files_val": [os.path.basename(f) for f in va_files],
        "n_train_window": int(len(Xtr)),
        "n_val_window": int(len(Xva)),
        "best_epoch": int(best_ep),
        "n_params": n_params,
        "flash_bytes_est": flash,
        "peak_ram_bytes_est": peak_ram,
        "act_scales": [float(s) for s in act_scales],
        "float_acc": acc_f,
        "int8_acc": acc_q,
        "int8_vs_float_agreement": agree,
        "logit_max_abs_err": max_err,
        "logit_mean_abs_err": mean_err,
        "per_class_recall_int8": rec,
        "confusion_int8": cm.tolist(),
        "labels": LABELS,
    }
    with open(os.path.join(args.out, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(args.out, "confusion_matrix.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"{'pred->':>8s}" + "".join(f"{n:>8s}" for n in LABELS) + "\n")
        for i, name in enumerate(LABELS):
            fh.write(f"{name:>8s}" + "".join(f"{v:8d}" for v in cm[i]) + "\n")
        fh.write(f"\nrecall: {rec}\n")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 2, figsize=(10, 3.5))
        ax[0].plot(hist["acc"], label="train")
        ax[0].plot(hist["val_acc"], label="val")
        ax[0].set_title("accuracy")
        ax[0].legend()
        ax[0].grid(alpha=.3)
        ax[1].plot(hist["loss"], label="train")
        ax[1].plot(hist["val_loss"], label="val")
        ax[1].set_title("loss")
        ax[1].legend()
        ax[1].grid(alpha=.3)
        fig.tight_layout()
        fig.savefig(os.path.join(args.out, "history.png"), dpi=140)
    except Exception as e:                       # noqa: BLE001
        print(f"[plot] 跳过：{e}")

    print("\n================ 结果 ================")
    print(f"结构              : {'-'.join(map(str, SIZES))}")
    print(f"参数量            : {n_params}")
    print(f"Flash 估算        : {flash} B")
    print(f"峰值激活 RAM 估算 : {peak_ram} B")
    print(f"浮点验证准确率    : {acc_f*100:.2f}%")
    print(f"int8 验证准确率   : {acc_q*100:.2f}%")
    print(f"int8 vs 浮点 一致 : {agree*100:.2f}%")
    print(f"logit 最大误差    : {max_err:.4f}（均值 {mean_err:.4f}）")
    print(f"各类召回          : { {k: round(v, 3) for k, v in rec.items()} }")
    print("混淆矩阵:")
    print(cm)
    print("=====================================")
    print(f"接着跑：python pc/export_c.py --npz {os.path.join(args.out, 'quant.npz')}")


if __name__ == "__main__":
    main()
