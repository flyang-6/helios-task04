# Tomorrow: retrain on your own collected data -> export -> build -> flash
# Usage (after collecting):  powershell -ExecutionPolicy Bypass -File D:\stm32\helios_task04\retrain.ps1
# Optional: -Data data -Out out

param(
    [string]$Data = "data",
    [string]$Out  = "out"
)

$ErrorActionPreference = "Stop"
$repo = "C:\Users\周飞洋\Documents\deepseek-harness\default-workspace\helios-task04"
$fw   = "D:\stm32\helios_task04"

Set-Location $repo

Write-Host "[1/4] train on $Data ..." -ForegroundColor Cyan
py pc/train.py --data $Data --out $Out
if ($LASTEXITCODE -ne 0) { throw "train failed" }

Write-Host "[2/4] export C weights ..." -ForegroundColor Cyan
py pc/export_c.py --npz "$Out\quant.npz"
if ($LASTEXITCODE -ne 0) { throw "export failed" }

Write-Host "[3/4] copy + build ..." -ForegroundColor Cyan
Copy-Item "$repo\firmware\Core\Inc\model_params.h" "$fw\App\" -Force
Copy-Item "$repo\firmware\Core\Src\model_params.c" "$fw\App\" -Force
& powershell -ExecutionPolicy Bypass -File "$fw\build.ps1"
if ($LASTEXITCODE -ne 0) { throw "build failed" }

Write-Host "[4/4] flash ..." -ForegroundColor Cyan
Set-Location $fw
pyocd flash -t stm32f407ve "build\helios_task04.elf"
if ($LASTEXITCODE -ne 0) { throw "flash failed" }

Write-Host ""
Write-Host "===== DEPLOY OK =====" -ForegroundColor Green
Write-Host "Serial 115200 -> watch \$P. Classes: still / walk / run"
