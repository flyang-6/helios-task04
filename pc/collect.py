"""串口采集：把 MPU 原始数据存成 CSV。

用法（在仓库根目录）：
    python pc/collect.py --port COM5 --baud 460800 --label walk --seconds 180

输出：data/<label>/<label>_<时间戳>.csv，列 = ms,ax,ay,az,gx,gy,gz（原始 int16）

固件端发送格式：$D,<ms>,<ax>,<ay>,<az>,<gx>,<gy>,<gz>\\r\\n
"""

import argparse
import os
import sys
import time
from datetime import datetime

import serial

from config import DATA_DIR, LABELS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, help="串口，如 COM5 或 /dev/ttyUSB0")
    ap.add_argument("--baud", type=int, default=460800)
    ap.add_argument("--label", required=True, choices=LABELS)
    ap.add_argument("--seconds", type=float, default=180.0, help="采集时长，0 表示按 Ctrl+C 结束")
    ap.add_argument("--outdir", default=DATA_DIR)
    args = ap.parse_args()

    outdir = os.path.join(args.outdir, args.label)
    os.makedirs(outdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(outdir, f"{args.label}_{stamp}.csv")

    try:
        ser = serial.Serial(args.port, args.baud, timeout=0.1)
    except serial.SerialException as e:
        sys.exit(f"打开串口失败：{e}")

    print(f"[collect] {args.port}@{args.baud}  标签={args.label}")
    print(f"[collect] 开始后请立刻开始动作，保持佩戴方式不变。Ctrl+C 可提前结束。")
    for i in range(3, 0, -1):
        print(f"  {i}...")
        time.sleep(1)
    print("[collect] GO")

    n = 0
    bad = 0
    buf = b""
    t0 = time.time()
    last_report = t0
    f = open(path, "w", encoding="utf-8", newline="")
    f.write("ms,ax,ay,az,gx,gy,gz\n")

    try:
        while True:
            if args.seconds > 0 and time.time() - t0 >= args.seconds:
                break
            chunk = ser.read(ser.in_waiting or 1)
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                line = line.decode("ascii", errors="ignore").strip()
                if not line.startswith("$D,"):
                    continue
                parts = line[3:].split(",")
                if len(parts) != 7:
                    bad += 1
                    continue
                try:
                    vals = [int(p) for p in parts]
                except ValueError:
                    bad += 1
                    continue
                f.write(",".join(str(v) for v in vals) + "\n")
                n += 1

            now = time.time()
            if now - last_report >= 2.0:
                rate = n / max(now - t0, 1e-6)
                print(f"\r[collect] {now - t0:6.1f}s  样本={n:6d}  实测速率={rate:5.1f} Hz  坏帧={bad}", end="")
                last_report = now
    except KeyboardInterrupt:
        print("\n[collect] 手动结束")
    finally:
        ser.close()
        f.close()

    dt = time.time() - t0
    rate = n / max(dt, 1e-6)
    print(f"\n[collect] 保存 {path}")
    print(f"[collect] {n} 样本 / {dt:.1f} s = {rate:.1f} Hz  坏帧 {bad}")
    if abs(rate - 100.0) > 5.0:
        print("[collect] !! 速率偏离 100 Hz 超过 5%，检查波特率/负载/丢帧；特征窗按 100 Hz 假设。")
    if n < 300:
        print("[collect] !! 样本少于 300（3 s），凑不出 2 s 窗口，丢弃重采。")


if __name__ == "__main__":
    main()
