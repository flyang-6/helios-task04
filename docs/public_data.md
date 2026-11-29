# 公开数据集：没有硬件时怎么把链路先跑通

结论先说：**MotionSense 最贴合本任务**（24 人、六轴、含走/跑/站/坐）。它不能替代你自己的
MPU6050 实测，但足以在接线之前把"特征 → 训练 → 量化 → 导出 → 编译"整条链路验证通过。

## 1. 候选对比

| 数据集 | 采样率 | 传感器 | 本任务需要的类别 | 体量 | 适配度 |
|---|---|---|---|---|---|
| [**MotionSense**](https://github.com/mmalekzadeh/motion-sense) | 50 Hz | 加速度 + 陀螺（6 轴） | **走 / 跑(jog) / 站+坐** 全有 | **zip 70 MB** | ★★★★★ 结构最干净，脚本直接读 zip |
| [UCI HAR](https://archive.ics.uci.edu/dataset/240/human+activity+recognition+using+smartphones) | 50 Hz | 加速度 + 陀螺 | **缺跑步** | 58 MB | ★★☆ 只有走/上楼/下楼/坐/站/躺 |
| [PAMAP2](https://archive.ics.uci.edu/dataset/231/pamap2+physical+activity+monitoring) | 100 Hz | 3 个 IMU（手/胸/踝），6 轴 | 走 / 跑 / 站 / 坐 全有 | **656 MB** | ★★★ 100 Hz 免插值，但列多、NaN 多、预处理重 |
| [USC-HAD](https://sipi.usc.edu/had/) | 100 Hz | 腰带 IMU 6 轴 | 走 / 跑 / 站 全有 | ~45 MB | ★★★ .mat 格式，需要 scipy 解包 |
| ICRS_LAB_HAR | 100 Hz | IMU | 走/跑/坐/站 全有 | 需下载 | ★★ 45 人，但获取门槛/格式不确定 |

> WISDM 只有**加速度**（20 Hz、无陀螺），要改 `config.py` 和固件的通道数，不划算。

## 2. 用 MotionSense（推荐路径）

### 2.1 获取

数据实体是**一个 zip（约 70 MB）**，不是散装 CSV：

```
https://github.com/mmalekzadeh/motion-sense/raw/master/data/A_DeviceMotion_data.zip
```

（备用镜像：`https://www.kaggle.com/malekzadeh/motionsense-dataset`）

**不需要解压**——`import_public.py` 可以直接读 zip。

zip 里长这样：

```
A_DeviceMotion_data/
├── wlk_7/sub_1.csv  sub_2.csv ... sub_24.csv
├── wlk_8/ ...
├── jog_9/ ...  jog_16/ ...
├── sit_5/ ...  std_6/ ...
└── dws_1/  ups_3/ ...        <- 用不到，脚本自动跳过
```

单个 CSV 有 13 列（第一列是 pandas 索引）：

```
索引, attitude.roll/pitch/yaw(3), gravity.x/y/z(3), rotationRate.x/y/z(3), userAcceleration.x/y/z(3)
```

* `gravity` + `userAcceleration` 相加 = 加速度计原始输出，单位 **g**
* `rotationRate` 单位 **rad/s**，脚本里 ×57.2958 转成 **dps**
* 采样 **50 Hz**，脚本线性插值到 100 Hz，跟固件对齐

### 2.2 转换

```bash
# 直接读 zip（推荐）
python pc/import_public.py --src A_DeviceMotion_data.zip --out data_motion

# 先跑通再说（每类只要 4 个文件，快很多）
python pc/import_public.py --src A_DeviceMotion_data.zip --out data_motion --max-per-class 4
```

也支持解压后的目录：`--src A_DeviceMotion_data` 或 `--src motion-sense/data`。

映射关系（`import_public.py` 里改 `ACT2LABEL` 即可调整）：

| MotionSense | 本项目标签 |
|---|---|
| `wlk`（walking） | `walk` |
| `jog`（jogging） | `run` |
| `sit` / `std` | `still` |
| `dws` / `ups` | 丢弃 |

产物：`data_motion/<label>/<label>_<活动>_<trial>_subN.csv`，**每个源文件一个 CSV**，
这样 `train.py` 的分组切分（按文件）天然对应"按人 + 按 trial"切分，不会泄漏。

### 2.3 训练

```bash
python pc/train.py --data data_motion --out out_motion
python pc/export_c.py --npz out_motion/quant.npz
```

得到的 `model_params.h/.c` 直接可以烧进板子——它证明的是**链路通**，不是**分类准**。

## 3. 域差异（写进文档是加分项，不是遮掩）

| 维度 | MotionSense | 你的系统 | 影响 |
|---|---|---|---|
| 佩戴位置 | 裤兜（iPhone 6s） | 手持 MPU6050 | **最大差异**：摆臂相位、加速度幅值都不同 |
| 采样率 | 50 Hz | 100 Hz | 已插值对齐；50 Hz 本身缺 25 Hz 以上信息 |
| 量程 | 手机约 ±16 g | MPU6050 ±8 g | 已选 ±8 g，跑步基本不削顶 |
| 器件噪声/带宽 | CoreMotion 融合后的 `gravity`（已分离重力） | 原始六轴 | 特征分布有偏移 |

**结论**：公开数据可以用来（a）验证代码链路、（b）当预训练/对照实验、（c）当兜底方案；
但**演示视频和最终精度必须用自己 MPU6050 采的数据**，否则"识别 MPU6050 数据"这一条站不住。

## 4. 怎么在开发文档里写（诚实且加分）

> 数据来源声明：模型先用 MotionSense 公开数据集（24 名受试者、50 Hz、iPhone 6s 裤兜采集）
> 验证整条部署链路，再用手持 MPU6050 自采数据（3 类 × 3 段 × 3 min）重新训练并完成板上实测。
> 公开数据与自采数据的域差异（佩戴位置、采样率、量程、器件带宽）见下表，这也是最终精度
> 低于公开数据基准的原因。

评委看重的是**你知道域差异在哪、怎么处理**，而不是假装没有。

## 5. 时间安排（截止 11/30 12:00）

| 时段 | 做什么 |
|---|---|
| 今天白天（不在电脑边） | 手机浏览器打开下面这个直链确认能下载（Wi-Fi 下顺手存到手机也行） |
| 今天下午/晚上 | 下载 zip（70 MB，**不用解压**）→ `import_public.py` → `train.py` → `export_c.py` → 编译烧录，验证链路 |
| 明天早上 | 接线采自采数据（27 min）→ 重训 → 覆盖权重 → 板上实测 |
| 明天上午 | 录视频、填文档、commit、提交 |

下载直链（手机浏览器可直接打开）：

```
https://github.com/mmalekzadeh/motion-sense/raw/master/data/A_DeviceMotion_data.zip
```

如果明天早上实在接不上线，就用公开数据训练的模型录演示（并在文档里说清楚数据来源），
总比交不上强。
