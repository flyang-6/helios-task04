"""串口查看器：过滤 $D 只显示统计，把 $P 排版打印出来。

用法（仓库根目录）：
    py pc/view.py                      # 自动选第一个串口
    py pc/view.py --port COM5
    py pc/view.py --port COM5 --baud 115200
"""

import argparse
import sys
import time

import serial
from serial.tools import list_ports


def pick_port():
    ports = list(list_ports.comports())
    if not ports:
        sys.exit("没找到串口：检查 USB-TTL 是否插上、驱动是否装")
    print("可用串口：")
    for i, p in enumerate(ports):
        print(f"  [{i}] {p.device}  {p.description}")
    return ports[0].device


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port")
    ap.add_argument("--baud", type=int, default=115200)
    args = ap.parse_args()

    port = args.port or pick_port()
    ser = serial.Serial(port, args.baud, timeout=0.2)
    print(f"\n打开 {port} @ {args.baud}，Ctrl+C 退出\n")

    buf = b""
    n_d = 0
    t_last = time.time()

    try:
        while True:
            chunk = ser.read(ser.in_waiting or 1)
            if chunk:
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    s = line.decode("ascii", errors="ignore").strip()
                    if not s:
                        continue
                    if s.startswith("$D,"):
                        n_d += 1
                        continue
                    if s.startswith("$P,"):
                        f = s[3:].split(",")
                        if len(f) >= 7:
                            print(f"  t={f[0]:>8s}ms  {f[2]:<6s}  "
                                  f"still={f[3]:>4s} walk={f[4]:>4s} run={f[5]:>4s}  "
                                  f"({f[6]}us)")
                        else:
                            print(s)
                        continue
                    print(s)          # #BOOT / #PRED / #HELP 等

            now = time.time()
            if now - t_last >= 1.0:
                print(f"  ---- $D 速率 {n_d} 帧/秒 ----")
                n_d = 0
                t_last = now
    except KeyboardInterrupt:
        print("\n退出")


if __name__ == "__main__":
    main()
