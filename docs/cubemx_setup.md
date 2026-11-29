# CubeMX 配置步骤（STM32F407VET6）

照着点，10 分钟能配完。**注意：芯片型号选 `STM32F407VETx`（100 脚）**，别选成 F407ZGTx。

## 1. 新建工程

1. CubeMX → `New Project` → 搜索 `STM32F407VE` → 选 `STM32F407VETx` → `Start Project`
2. `Project Manager`
   - Toolchain: `STM32CubeIDE`
   - Code Generator: 勾 `Generate peripheral initialization as a pair of .c/.h files per peripheral`

## 2. 时钟（RCC / Clock Configuration）

`System Core → RCC`：High Speed Clock (HSE) = `Crystal/Ceramic Resonator`

`Clock Configuration` 里填：

| 项 | 值 |
|---|---|
| Input frequency | 8 MHz |
| PLLM | 8 |
| PLLN | 336 |
| PLLP | 2 |
| PLLQ | 7 |
| SYSCLK (HCLK) | 168 MHz |
| APB1 Prescaler | /4 → 42 MHz |
| APB2 Prescaler | /2 → 84 MHz |

> 板子上的晶振如果是 25 MHz，把 PLLM 改成 25、PLLN 改成 336 并重算；不确定就看板子丝印。

## 3. I2C1（MPU6050）

| 引脚 | 功能 |
|---|---|
| PB8 | I2C1_SCL |
| PB9 | I2C1_SDA |

`Connectivity → I2C1` → `I2C`：

- Speed Mode: `Fast Mode`
- I2C Clock Speed: `400000` Hz

> PB6/PB7 也是 I2C1 的默认脚，如果你的板子这两个脚更空，换成它们也行（AF4 一样）。
> GY-521 模块自带 4.7 k 上拉，不用外接；如果没有，SCL/SDA 各接一个 4.7 k 到 3.3 V。

## 4. USART1（串口）

| 引脚 | 功能 |
|---|---|
| PA9 | USART1_TX |
| PA10 | USART1_RX |

`Connectivity → USART1` → Mode: `Asynchronous`

- Baud Rate: `460800`
- Word Length: 8 Bits
- Parity: None
- Stop Bits: 1

`NVIC Settings` 里勾上 **`USART1 global interrupt`**（不勾也能跑，但按 'r'/'p' 切换模式无效）。

## 5. TIM6（100 Hz 采样节拍）

`Timers → TIM6`：

- Activated: ✔
- Prescaler (PSC): `83`
- Counter Period (ARR): `9999`
- 其它默认

> 84 MHz / 84 = 1 MHz；1 MHz / 10000 = **100 Hz**。

`NVIC Settings` 勾 **`TIM6 global interrupt`**。

## 6. 生成代码并加 3 处调用

`GENERATE CODE`，然后在 `Core/Src/main.c` 里补：

```c
/* USER CODE BEGIN Includes */
#include "app.h"
/* USER CODE END Includes */
```

```c
  /* USER CODE BEGIN 2 */
  App_Init(&huart1, &hi2c1);
  HAL_TIM_Base_Start_IT(&htim6);
  /* USER CODE END 2 */
```

```c
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    App_Loop();
    /* USER CODE END WHILE */
    /* USER CODE BEGIN 3 */
  }
  /* USER CODE END 3 */
```

```c
/* USER CODE BEGIN 4 */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
  if (htim->Instance == TIM6) {
    App_OnSampleTick();
  }
}
/* USER CODE END 4 */
```

## 7. 放入本仓库的固件文件

把 `firmware/Core/Inc/*.h` 拷到工程的 `Core/Inc/`，`firmware/Core/Src/*.c` 拷到 `Core/Src/`。
CubeIDE 会自动编译 `Core/Src` 下的所有 `.c`，不用手动加进工程。

需要的文件：

```
Core/Inc/  mpu6050.h  features.h  nn.h  app.h  model_params.h
Core/Src/  mpu6050.c  features.c  nn.c  app.c  model_params.c
```

## 8. 编译选项

- `Project → Properties → C/C++ Build → Settings → MCU GCC Compiler → Optimization`
  建议 `-O2`（默认 `-O0` 时 int8 卷积会慢一些，但本网络很小，`-O0` 也就几十微秒）
- 不需要开 `Use float with printf`（固件里不用 `%f`）
- `-lm` 默认已链接（`expf`/`sqrtf`）

## 9. 烧录后自检

打开串口（460800）应看到：

```
#BOOT,task04,mpu=0x68,st=0,fs=100,win=200,step=50,act_ram=78
#PRED,t_ms,cls,name,p_still,p_walk,p_run,lat_us
#HELP:'r'raw 'p'pred '?'help
```

- `st=0` 正常；`st=1` I2C 不通；`st=2` WHO_AM_I 不对
- 静止放 2 s 后应每 0.5 s 打一行 `$P`
- 发 `r` 开始原始流，用 `pc/collect.py` 采集；发 `p` 回到推理输出
