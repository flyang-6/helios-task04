# Helios Task04 build script (ASCII only, avoids paste/line-wrap issues)
# Usage:  powershell -ExecutionPolicy Bypass -File D:\stm32\helios_task04\build.ps1

$ErrorActionPreference = "Stop"
$root = "D:\stm32\helios_task04"
Set-Location $root

Write-Host "[1/3] locating ninja..." -ForegroundColor Cyan
$ninja = $null
$cmd = Get-Command ninja -ErrorAction SilentlyContinue
if ($cmd) { $ninja = $cmd.Source }
if (-not $ninja) {
    $pkg = "C:\Users\$env:USERNAME\AppData\Local\Microsoft\WinGet\Packages"
    if (Test-Path $pkg) {
        $f = Get-ChildItem $pkg -Recurse -Filter ninja.exe -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($f) { $ninja = $f.FullName }
    }
}
if (-not $ninja) { throw "ninja.exe not found; install Ninja or fix PATH" }
Write-Host "      ninja = $ninja"

Write-Host "[2/3] cmake configure..." -ForegroundColor Cyan
if (Test-Path "$root\build") { Remove-Item "$root\build" -Recurse -Force }

cmake -S . -B build -G "Ninja" `
      "-DCMAKE_MAKE_PROGRAM=$ninja" `
      "-DCMAKE_TOOLCHAIN_FILE=$root\cmake\gcc-arm-none-eabi.cmake"
if ($LASTEXITCODE -ne 0) { throw "cmake configure failed" }

Write-Host "[3/3] build..." -ForegroundColor Cyan
cmake --build build
if ($LASTEXITCODE -ne 0) { throw "build failed" }

$elf = "$root\build\helios_task04.elf"
if (-not (Test-Path $elf)) { throw "elf not produced" }

Write-Host ""
Write-Host "===== BUILD OK =====" -ForegroundColor Green
Write-Host "elf: $elf"
Write-Host ""
Write-Host "next step (probe connected):" -ForegroundColor Yellow
Write-Host "  pyocd flash -t stm32f407ve build\helios_task04.elf" -ForegroundColor Yellow
