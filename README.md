# Helios 27 电控组考核 · 任务04 Embedded AI

在 **STM32F407VET6** 上部署一个小型神经网络，用 **MPU6050** 的六轴数据判断人体运动状态
（**静止 still / 走路 walk / 跑步 run**）。

```
MPU6050 --软件I2C--> 100 Hz 采样 --> 2 s 滑窗(步长 0.5 s) --> 39 维时域特征
   --> 39-32-16-3 全连接网络(int8 定点) --> argmax --> 串口 $P 输出
```

| 项 | 值 |
|---|---|
| 模型 | 3 层 MLP，参数量 1859，int8 后约 2.2 KB |
| 量化 | 权重 per-channel 对称 int8 + 激活 per-tensor 对称 int8，zero_point=0 |
| 推理 | **自写定点算子**（int8×int8→int32，`(acc*mult+2^30)>>31` 重缩放），与 PC 端逐位同构 |
| 训练 | **纯 numpy** 手写前向/反向/Adam，不依赖 TensorFlow/PyTorch |
| 板上资源 | Flash 19.2 KB / RAM 8.5 KB，单次推理约 500 µs（含 UART 计时口径见文档） |
| 精度 | 公开数据（MotionSense）浮点 99.43% / int8 99.42% |

## 目录

```
helios-task04/
├─ pc/                     PC 端工具（Python，仅需 numpy + pyserial）
│  ├─ config.py            全局常量（100Hz / 2s窗 / 0.5s步长 / 39维特征 / 3标签）
│  ├─ features.py          39 维特征（与 stm32/App/features.c 逐项对应）
│  ├─ collect.py           串口采集 + 打标签 -> data/<label>/*.csv
│  ├─ import_public.py     公开数据集（MotionSense）转本仓库 CSV 格式
│  ├─ make_synth.py        合成数据，仅用于链路自检
│  ├─ train.py             训练 + 手工 int8 PTQ + 精度/误差评估
│  ├─ export_c.py          量化权重 -> stm32/App/model_params.h/.c
│  └─ view.py              串口查看器（过滤 $D，美化 $P）
├─ stm32/                  STM32F407VET6 固件工程（CMake + arm-none-eabi-gcc，裸机）
│  ├─ CMakeLists.txt       独立工程，不依赖 CubeMX/CubeIDE
│  ├─ cmake/               工具链（168 MHz / hard-float / newlib-nano）
│  ├─ Core/Src/main.c      时钟、USART1、TIM6 100 Hz 中断
│  ├─ App/Task04App.c      采样 + 滑窗 + 推理 + 串口输出
│  ├─ App/mpu6050.c        MPU6050 驱动（软件 I2C，PB8/PB9）
│  ├─ App/features.c       BOARD 端 39 维特征
│  ├─ App/nn.c             自写 int8 定点算子
│  ├─ App/model_params.*   量化权重（由 pc/export_c.py 生成）
│  ├─ build.ps1            一键编译
│  ├─ deploy.ps1           一键：公开数据 -> 训练 -> 导出 -> 编译 -> 烧录
│  ├─ retrain.ps1          一键：自采数据 -> 训练 -> 导出 -> 编译 -> 烧录
│  └─ collect_all.ps1      一键采集三类动作（带倒计时/休息）
├─ out_motion/             模型交付物：model.npz / quant.npz / metrics.json / 混淆矩阵
├─ docs/
│  ├─ protocol.md          串口协议（$D 原始流 / $P 推理结果）
│  ├─ dev_doc.md           开发文档（方案、参数、实测数据、误差分析）
│  ├─ collect_protocol.md  手持采集规程（握持、动作定义、自检）
│  └─ public_data.md       公开数据集说明与域差异分析
└─ data/                   自采 CSV（不进仓库）
```

## 硬件

| MPU6050 | STM32F407VET6 |
|---|---|
| VCC | 3.3V |
| GND | GND |
| SCL | **PB8** |
| SDA | **PB9** |
| AD0 | GND（或悬空，地址 0x68） |

SWD 调试：SWDIO→PA13，SWCLK→PA14，GND 共地。串口：USART1 PA9(TX)/PA10(RX)，**115200**。

## 快速开始

```bash
# 0) 依赖（只有两个小包）
py -m pip install numpy pyserial

# 1) 采集自采数据（三类各 90~180 秒，手持、握姿不变）
py pc/collect.py --port COM4 --baud 115200 --label still --seconds 180
py pc/collect.py --port COM4 --baud 115200 --label walk  --seconds 180
py pc/collect.py --port COM4 --baud 115200 --label run   --seconds 180

# 2) 训练 + 量化
py pc/train.py

# 3) 导出权重（直接写进 stm32/App/）
py pc/export_c.py

# 4) 编译 + 烧录
powershell -ExecutionPolicy Bypass -File stm32/build.ps1
cd stm32 && pyocd flash -t stm32f407ve build\helios_task04.elf
```

用公开数据跑通链路：`py pc/import_public.py --src A_DeviceMotion_data.zip --out data_motion`
然后 `py pc/train.py --data data_motion --out out_motion`。

## 串口输出

```
#BOOT,task04,mpu=0x68,st=0,fs=100,win=200,step=50,act_ram=78
#PRED,t_ms,cls,name,p_still,p_walk,p_run,lat_us
$D,15234,1234,-567,16002,12,-8,3                <- 原始值，100 Hz，采集用
$P,20450,1,walk,12,961,27,38                    <- 推理结果，2 Hz，演示用
```

`st`：0 正常 / 1 I2C 不通 / 2 WHO_AM_I 不识别（0x70 为 MPU6500 兼容，已支持）。

## 提交清单对照

| 提交项 | 本仓库对应 |
|---|---|
| 模型文件与转换脚本 | `out_motion/model.npz`、`out_motion/quant.npz`、`pc/export_c.py` |
| Git 仓库（完整 commit） | 本仓库，按功能分阶段提交 |
| 开发文档（实测数据） | `docs/dev_doc.md` |
| 演示视频 | `docs/video/demo.mp4`（上位机实时输出） |
| AI 对话记录 | `docs/ai_session/` |

## 常见问题

**串口没数据**：`$D` 只在 I2C 读取成功时才输出；`st=1` 时只有开机那一行 `#BOOT`。
先确认 MPU 接线，再按复位键。

**准确率低**：先看 `out_motion/confusion_matrix.txt`；最常见原因是训练数据与演示时的
握持方式/佩戴位置不一致（公开数据是裤兜采集，手持演示必然掉点，见 `docs/public_data.md`）。

**板上与 PC 结果不一致**：确认两边用的是同一次 `pc/export_c.py` 生成的 `model_params.h`。
