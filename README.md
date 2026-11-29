# Helios 27 电控组考核 · 任务04 Embedded AI

在 **STM32F407VET6** 上部署一个小型神经网络，用 **MPU6050** 的六轴数据判断人体运动状态
（**静止 / 走路 / 跑步**）。

方案概览：

```
MPU6050 --I2C--> 100 Hz 采样 --> 2 s 滑窗(步长 0.5 s) --> 39 维时域特征
      --> 39-32-16-3 全连接网络(int8 定点) --> argmax --> 串口输出
```

* 模型：3 层 MLP，参数量约 1.9 k，int8 量化后权重 < 2 KB
* 推理：自写定点算子（int8 权重 + int32 累加 + 定点重缩放），无第三方依赖
* 量化：per-channel 对称量化（权重）+ per-tensor 对称量化（激活），训练集校准

## 目录

```
helios-task04/
├─ pc/                       PC 端工具（Python）
│  ├─ config.py              全局常量，PC 与固件必须一致
│  ├─ features.py            特征提取（与 firmware/features.c 逐项对应）
│  ├─ collect.py             串口采集 + 打标签，输出 CSV
│  ├─ import_public.py       公开数据集（MotionSense）转本仓库 CSV 格式
│  ├─ make_synth.py          合成数据，仅用于链路自检
│  ├─ train.py               训练 + 量化 + 精度/误差评估
│  └─ export_c.py            量化权重 -> model_params.h / .c
├─ firmware/Core/            直接拷进 CubeIDE 工程的文件
│  ├─ Inc/  mpu6050.h features.h nn.h app.h model_params.h
│  └─ Src/  mpu6050.c features.c nn.c app.c model_params.c
├─ docs/
│  ├─ cubemx_setup.md        CubeMX 配置步骤（照着点）
│  ├─ protocol.md            串口协议
│  ├─ public_data.md         公开数据集（无硬件时先跑通链路）
│  └─ dev_doc.md             开发文档模板（提交用，需你补实测数据）
└─ data/                     采集到的 CSV（不进 git）
```

## 快速开始

```bash
# 0) 装依赖（Windows，Python 3.10–3.12）
python -m pip install -r pc/requirements.txt

# 1) 采集：每类 3 分钟，建议每类 3 个文件（换人/换佩戴方式各一个）
python pc/collect.py --port COM5 --baud 460800 --label still --seconds 180
python pc/collect.py --port COM5 --baud 460800 --label walk  --seconds 180
python pc/collect.py --port COM5 --baud 460800 --label run   --seconds 180

# 2) 训练 + 量化 + 评估（输出到 out/）
python pc/train.py

# 3) 导出 C 权重（覆盖 firmware/Core/Inc/model_params.h + Src/model_params.c）
python pc/export_c.py
```

然后把 `firmware/Core/**` 里的文件拷进 CubeIDE 工程，按 `docs/cubemx_setup.md` 配置并补 3 行代码，
编译烧录即可。

## 数据要求（很重要）

* 每类 **≥ 3 个文件**，总时长 ≥ 3 分钟/类。原因：训练/验证必须**按文件分组切分**，
  否则同一段运动的相邻窗口同时出现在训练集和验证集，准确率会虚高。
* **佩戴方式全程固定**：本项目定为**手持**（右手掌心握持、自然摆臂、握持角度不变），
  见 `docs/collect_protocol.md`。换握法等于换分布。
* 采集时先静止 5 s 让陀螺零偏稳定；固件启动时会自动做陀螺校准，采集时保持不动。
* 文件名不用管，`collect.py` 按 `data/<label>/<时间戳>.csv` 自动存。

## 提交清单对照

| 提交项 | 本仓库对应 |
|---|---|
| 模型文件与转换脚本 | `out/model.npz`、`out/quant.npz`、`pc/export_c.py` |
| Git 仓库（完整 commit） | 按阶段提交，见 `docs/dev_doc.md` 末尾的 commit 计划 |
| 开发文档 | `docs/dev_doc.md`（补实测数据） |
| 演示视频 | 见 `docs/dev_doc.md` 的分镜 |
| AI 对话记录 | 把本会话记录导出后放 `docs/ai_session/` |

## 常见问题

**串口没数据 / 乱码**：波特率必须和 CubeMX 里的 USART1 一致（默认 460800）；TX/RX 是否交叉接；
`#BOOT,...` 这行有没有打印。

**打印 `status=2`（ERR_ID）**：WHO_AM_I 不是 0x68 或 0x70。山寨 GY-521 有的贴 MPU6500（ID=0x70），
本驱动已兼容；若读到 0x00 或 0xFF，是 I2C 没通（接线/上拉/地址）。

**准确率很低（≈33%）**：三种可能——① 采集时标签和实际动作不一致；② 训练集和验证集按窗口随机切分
导致虚高，反过来测试时崩塌；③ 佩戴方式变了。先看 `out/confusion_matrix.txt`。

**板上结果和 PC 不一致**：先确认两边用的是同一份 `model_params.h`（`pc/export_c.py` 重新生成过），
再看串口打印的特征是否在合理范围。
