# One-click: import public dataset -> train -> export -> copy weights -> build -> flash
# Usage:
#   powershell -ExecutionPolicy Bypass -File D:\stm32\helios_task04\deploy.ps1 -Zip "D:\下载\A_DeviceMotion_data.zip"

param(
    [Parameter(Mandatory = $true)][string]$Zip
)

$ErrorActionPreference = "Stop"

$repo = "C:\Users\周飞洋\Documents\deepseek-harness\default-workspace\helios-task04"
$fw = "D:\stm32\helios_task04"

if (-not (Test-Path $Zip)) { throw "zip not found: $Zip" }
if (-not (Test-Path $repo)) { throw "repo not found: $repo" }

Set-Location $repo

Write-Host "[1/5] import public dataset..." -ForegroundColor Cyan
py pc/import_public.py --src $Zip --out data_motion
if ($LASTEXITCODE -ne 0) { throw "import failed" }

Write-Host "[2/5] train + quantize..." -ForegroundColor Cyan
py pc/train.py --data data_motion --out out_motion
if ($LASTEXITCODE -ne 0) { throw "train failed" }

Write-Host "[3/5] export C weights..." -ForegroundColor Cyan
py pc/export_c.py --npz out_motion/quant.npz
if ($LASTEXITCODE -ne 0) { throw "export failed" }

Write-Host "[4/5] copy weights into firmware project..." -ForegroundColor Cyan
Copy-Item "$repo\firmware\Core\Inc\model_params.h" "$fw\App\" -Force
Copy-Item "$repo\firmware\Core\Src\model_params.c" "$fw\App\" -Force

Write-Host "[5/5] build + flash..." -ForegroundColor Cyan
& powershell -ExecutionPolicy Bypass -File "$fw\build.ps1"
if ($LASTEXITCODE -ne 0) { throw "build failed" }

Set-Location $fw
pyocd flash -t stm32f407ve "build\helios_task04.elf"
if ($LASTEXITCODE -ne 0) { throw "flash failed" }

Write-Host ""
Write-Host "===== DEPLOY OK =====" -ForegroundColor Green
Write-Host "Open serial 115200 and check #BOOT ... st=0, then watch \$P lines."
