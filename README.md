# Helios 27 电控组考核 · 任务04 Embedded AI

在 **STM32F407VET6** 上部署一个小型神经网络，识别 **手持 MPU6050** 的六轴数据，
判断人体运动状态：**静止 still / 走路 walk / 跑步 run**。

```
MPU6050 ──软件I2C(PB8/PB9)──> 100 Hz 采样 ──> 2 s 滑窗(步长 0.5 s) ──> 39 维时域特征
        ──> 39-32-16-3 全连接(int8 定点) ──> argmax ──> 串口 $P / SWD 上位机
```

## 结果速览

| 项 | 数值 |
|---|---|
| 验证准确率（自采数据） | **浮点 97.30% / int8 96.12%**（一致率 98.48%） |
| 各类召回（int8） | still 96.4% / walk 94.0% / run 97.4% |
| 参数量 | **1859**（39×32+32 + 32×16+16 + 16×3+3） |
| 模型 Flash | **2232 B**（权重 1808 + bias 204 + mult 204 + 常量 16） |
| 整机 Flash / RAM | 19208 B / 8456 B |
| 峰值激活 RAM | **78 B**（双缓冲 2×39） |
| 单次推理时延 | **499 µs**（DWT 计数，168 MHz） |
| 采样 | 100 Hz，I2C 零错误 |
| 数据量 | still 265 s、walk 119 s、run 120 s（自采，手持原地动作） |

## 目录

```
helios-task04/
├─ pc/                         PC 端工具（Python，仅需 numpy + pyserial）
│  ├─ config.py                全局常量：100 Hz / 2 s 窗 / 0.5 s 步长 / 39 维特征 / 3 标签
│  ├─ features.py              39 维特征（与 stm32/App/features.c 逐项对应）
│  ├─ collect.py               串口采集 + 打标签 -> data/<label>/*.csv
│  ├─ swd_capture.py           SWD 采集（串口不可用时的备用通道，直接读 RAM 滑窗）
│  ├─ swd_view.py              SWD 上位机：实时显示类别/概率/时延
│  ├─ import_public.py         公开数据集 MotionSense -> 本仓库 CSV 格式
│  ├─ make_synth.py            合成数据，仅用于链路自检
│  ├─ train.py                 训练 + 手工 int8 PTQ + 精度/误差评估（纯 numpy）
│  └─ export_c.py              量化权重 -> stm32/App/model_params.h/.c
├─ stm32/                      STM32F407VET6 固件工程（CMake + arm-none-eabi-gcc，裸机）
│  ├─ CMakeLists.txt           独立工程，不依赖 CubeMX / CubeIDE
│  ├─ cmake/                   工具链（168 MHz / hard-float / newlib-nano）
│  ├─ Core/Src/main.c          时钟、USART1(115200)、TIM6 100 Hz 中断
│  ├─ App/Task04App.c          采样 + 滑窗 + 推理 + 串口输出 + 供上位机读取的全局量
│  ├─ App/mpu6050.c            MPU6050 驱动（软件 I2C，含总线恢复与量程回读校验）
│  ├─ App/features.c           板上 39 维特征
│  ├─ App/nn.c                 自写 int8 定点算子
│  ├─ App/model_params.*       量化权重（由 pc/export_c.py 生成）
│  ├─ build.ps1                一键编译
│  ├─ collect_all.ps1          一键采集（带倒计时/休息，支持 -Classes -Reps -Seconds）
│  ├─ collect_swd.ps1          同上，走 SWD 采集
│  ├─ retrain.ps1              一键：自采数据 -> 训练 -> 导出 -> 编译 -> 烧录
│  └─ deploy.ps1               一键：公开数据 -> 训练 -> 导出 -> 编译 -> 烧录
├─ out/                        自采数据模型交付物（model.npz / quant.npz / metrics.json）
├─ out_motion/                 公开数据预训练结果（对照）
├─ data/                      自采 CSV（不进仓库）
└─ docs/
   ├─ dev_doc.md              开发文档：方案、参数、实测、误差分析、问题记录
   ├─ protocol.md             串口协议（$D 原始流 / $P 推理结果）
   ├─ collect_protocol.md     手持采集规程
   ├─ public_data.md          公开数据集与域差异分析
   ├─ ai_session/             AI 对话记录（整理版 + 原始截图位）
   └─ video/demo.mp4          演示视频（上位机实时输出）
```

## 硬件接线

| MPU6050 | STM32F407VET6 | DAP 探针 | STM32F407VET6 |
|---|---|---|---|
| VCC | 3.3V | SWDIO | PA13 |
| GND | GND | SWCLK | PA14 |
| SCL | **PB8** | GND | GND |
| SDA | **PB9** | RX | **PA9**（USART1 TX） |
| AD0 | GND/悬空 | TX | PA10（可选） |

串口 **115200 8N1**。MPU6500 兼容模块（WHO_AM_I=0x70）已支持。

## 快速开始

```bash
# 0) 依赖（只有两个小包，不需要 TensorFlow）
py -m pip install numpy pyserial

# 1) 采集自采数据（原地走/跑，手持、握姿不变）
py pc/collect.py --port COM4 --baud 115200 --label still --seconds 60
py pc/collect.py --port COM4 --baud 115200 --label walk  --seconds 60
py pc/collect.py --port COM4 --baud 115200 --label run   --seconds 60

# 2) 训练 + 量化
py pc/train.py

# 3) 导出权重（直接写进 stm32/App/）
py pc/export_c.py

# 4) 编译 + 烧录
powershell -ExecutionPolicy Bypass -File stm32/build.ps1
cd stm32 && pyocd flash -t stm32f407ve build\helios_task04.elf
```

一键版（Windows）：

```powershell
powershell -ExecutionPolicy Bypass -File D:\stm32\helios_task04\collect_all.ps1 -Classes walk,run -Reps 2 -Seconds 60
powershell -ExecutionPolicy Bypass -File D:\stm32\helios_task04\retrain.ps1
```

没有硬件时，用公开数据跑通链路：

```bash
py pc/import_public.py --src A_DeviceMotion_data.zip --out data_motion
py pc/train.py --data data_motion --out out_motion
```

## 上位机

串口线不稳时用 SWD 直接读固件里的 `g_t04_*` 变量，等价于一个监视器：

```bash
py pc/swd_view.py
#   [  42]  walk  | still:  5.1%  walk: 91.2%  run:  3.7% | 499 us
```

任务书允许"串口、屏幕或上位机"任一形式观察输出。

## 串口输出

```
#BOOT,task04,mpu=0x70,st=0,ac=0x10,gc=0x08,fs=100,win=200,step=50,act_ram=78
#PRED,t_ms,cls,name,p_still,p_walk,p_run,lat_us
$D,15234,1234,-567,16002,12,-8,3     <- 原始值，100 Hz，采集用
$P,20450,1,walk,12,961,27,38         <- 推理结果，2 Hz，演示用
```

## 已知局限（详见 dev_doc 第 6 节）

1. **原地采集**：为避免杜邦线牵拉，走/跑是原地做的；真实行走时可能需要重新校准。
2. **演示视频人物未入镜**：机位限制，视频只拍到上位机输出。
3. **板上精度只做定性验证**：未做"每类 10 次数判对几次"的计数统计。

## 提交物对照

| 要求 | 本仓库 |
|---|---|
| 模型文件与转换脚本 | `out/model.npz`、`out/quant.npz`、`pc/export_c.py` |
| Git 仓库（完整 commit） | 本仓库，按功能分阶段提交 |
| 开发文档（含实测数据） | `docs/dev_doc.md` |
| 演示视频 | `docs/video/demo.mp4` |
| AI 对话记录 | `docs/ai_session/` |
