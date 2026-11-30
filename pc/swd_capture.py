"""通过 SWD 从板子 RAM 取数据（串口不通时的备用采集通道）。

原理：固件 features.c 里 `s_win` 是 200×6 的 float 滑窗（g / dps），每 50 个样本整体左移，
所以最后 50 行永远是最新的一段。每次连读两次最后 50 行，两次一致才认为没被移位打断，
内容变了就当成新的 0.5 s 数据追加。

只读 1200 字节（约 76 ms/次），不用 UART。

用法（仓库根目录）：
    py pc/swd_capture.py --label walk --seconds 90
"""

import argparse
import os
import subprocess
import time

import numpy as np

WIN = 200
NCH = 6
STEP = 50
TAIL_BYTES = STEP * NCH * 4
TAIL_OFFSET = (WIN - STEP) * NCH * 4
FS = 100.0

NM_CANDIDATES = [
    r"D:\arm\14.3 rel1\bin\arm-none-eabi-nm.exe",
    "arm-none-eabi-nm",
]


def find_addr(elf, symbol):
    for nm in NM_CANDIDATES:
        try:
            out = subprocess.run([nm, elf], capture_output=True, text=True, timeout=20)
        except Exception:
            continue
        if out.returncode != 0:
            continue
        for line in out.stdout.splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[2] == symbol:
                return int(parts[0], 16)
    raise SystemExit(f"symbol {symbol} not found, use --addr")


def read_block(target, addr, n, tries=4):
    for _ in range(tries):
        try:
            return bytes(target.read_memory_block8(addr, n))
        except Exception:
            time.sleep(0.2)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--seconds", type=float, default=90.0)
    ap.add_argument("--out", default="data_swd")
    ap.add_argument("--elf", default=r"D:\stm32\helios_task04\build\helios_task04.elf")
    ap.add_argument("--addr", default=None)
    args = ap.parse_args()

    addr = int(args.addr, 16) if args.addr else find_addr(args.elf, "s_win")
    tail = addr + TAIL_OFFSET
    print(f"[swd] s_win @ 0x{addr:08X}  tail @ 0x{tail:08X}")

    from pyocd.core.helpers import ConnectHelper

    session = ConnectHelper.session_with_chosen_probe(target_override="stm32f407ve")
    session.open()
    target = session.target
    target.resume()          # 连接时会 halt 内核，读之前必须让它继续跑

    outdir = os.path.join(args.out, args.label)
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, f"{args.label}_{time.strftime('%Y%m%d_%H%M%S')}.csv")

    blocks = []
    last = None
    t0 = time.time()
    n_conflict = 0
    n_dup = 0

    print(f"[swd] recording {args.label} for {args.seconds:.0f}s ...")
    try:
        while time.time() - t0 < args.seconds:
            try:
                ra = read_block(target, tail, TAIL_BYTES)
                time.sleep(0.08)
                rb = read_block(target, tail, TAIL_BYTES)
            except Exception:
                n_conflict += 1
                time.sleep(0.5)
                continue
            if ra is None or rb is None:
                n_conflict += 1
                time.sleep(0.3)
                try:
                    target.resume()
                except Exception:
                    pass
                continue
            a = np.frombuffer(ra, dtype="<f4").reshape(STEP, NCH)
            b = np.frombuffer(rb, dtype="<f4").reshape(STEP, NCH)
            if not np.array_equal(a, b):
                n_conflict += 1
                continue
            if last is not None and np.array_equal(a, last):
                n_dup += 1
                continue
            blocks.append(a.copy())
            last = a.copy()
            got = len(blocks) * STEP
            print(f"\r[swd] {time.time()-t0:5.1f}s  samples {got:6d}  torn {n_conflict}  dup {n_dup}", end="")
            time.sleep(0.05)
    except KeyboardInterrupt:
        print("\n[swd] interrupted")
    finally:
        target.resume()
        session.close()

    if not blocks:
        raise SystemExit("no data captured: board running? MPU connected?")

    data = np.vstack(blocks).astype(np.float32)
    t = (np.arange(len(data)) / FS).astype(np.float32)
    np.savetxt(path, np.column_stack([t, data]), delimiter=",", fmt="%.6g",
               header="t,ax,ay,az,gx,gy,gz", comments="")

    dur = len(data) / FS
    mag = np.linalg.norm(data[:, 0:3], axis=1)
    print(f"\n[swd] saved {path}")
    print(f"[swd] {len(data)} samples = {dur:.1f} s, |a| mean {mag.mean():.3f} g, torn {n_conflict}, dup {n_dup}")
    if dur < args.seconds * 0.8:
        print(f"[swd] WARNING: only {dur:.0f}s of {args.seconds:.0f}s")


if __name__ == "__main__":
    main()
