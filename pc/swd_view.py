"""SWD 上位机：不经串口，直接从板子 RAM 读推理结果并显示。

任务书要求"输出能被观察到（串口、屏幕或上位机）"，本机串口线不稳定，这里用 SWD
读固件里的 g_t04_* 变量，效果等价于一个上位机监视器。

用法（仓库根目录）：
    py pc/swd_view.py
    py pc/swd_view.py --seconds 60
"""

import argparse
import struct
import subprocess
import sys
import time

LABELS = ["still", "walk", "run"]
NM_CANDIDATES = [
    r"D:\arm\14.3 rel1\bin\arm-none-eabi-nm.exe",
    "arm-none-eabi-nm",
]


def find_syms(elf, names):
    for nm in NM_CANDIDATES:
        try:
            out = subprocess.run([nm, elf], capture_output=True, text=True, timeout=20)
        except Exception:
            continue
        if out.returncode != 0:
            continue
        found = {}
        for line in out.stdout.splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[2] in names:
                found[parts[2]] = int(parts[0], 16)
        if len(found) == len(names):
            return found
    raise SystemExit("symbols not found; pass --elf pointing at the built elf")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default=r"D:\stm32\helios_task04\build\helios_task04.elf")
    ap.add_argument("--seconds", type=float, default=0, help="0 = run until Ctrl+C")
    args = ap.parse_args()

    sym = find_syms(args.elf, ["g_t04_cls", "g_t04_prob", "g_t04_lat_us", "g_t04_win"])

    from pyocd.core.helpers import ConnectHelper

    session = ConnectHelper.session_with_chosen_probe(target_override="stm32f407ve")
    session.open()
    target = session.target
    target.resume()

    print("=== task04 上位机（SWD） ===")
    print("  hold still / walk / jog，Ctrl+C 退出\n")

    t0 = time.time()
    last_win = -1
    try:
        while True:
            if args.seconds and time.time() - t0 > args.seconds:
                break
            try:
                cls = target.read32(sym["g_t04_cls"])
                raw = bytes(target.read_memory_block8(sym["g_t04_prob"], 12))
                p = struct.unpack("<3f", raw)
                lat = target.read32(sym["g_t04_lat_us"])
                win = target.read32(sym["g_t04_win"])
            except Exception:
                time.sleep(0.3)
                try:
                    target.resume()
                except Exception:
                    pass
                continue

            if win != last_win and 0 <= cls < 3:
                last_win = win
                bar = "  ".join(f"{LABELS[i]}:{p[i]*100:5.1f}%" for i in range(3))
                print(f"  [{win:5d}]  {LABELS[cls]:<5s} | {bar} | {lat} us")
            time.sleep(0.25)
    except KeyboardInterrupt:
        print("\nquit")
    finally:
        try:
            target.resume()
        except Exception:
            pass
        session.close()


if __name__ == "__main__":
    main()
