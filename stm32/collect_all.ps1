# Collect all three classes in one go (with countdown + rest between).
# Usage:  powershell -ExecutionPolicy Bypass -File D:\stm32\helios_task04\collect_all.ps1
# Optional: -Port COM4 -Seconds 90 -Reps 1

param(
    [string]$Port = "COM4",
    [int]$Seconds = 90,
    [int]$Reps = 1
)

$ErrorActionPreference = "Stop"
$repo = "C:\Users\周飞洋\Documents\deepseek-harness\default-workspace\helios-task04"
Set-Location $repo

$plan = @(
    @{ label = "still"; tip = "坐着或站着，手持板子保持不动（别放桌上）" },
    @{ label = "walk";  tip = "自然走路，绕电脑桌走小圈，手臂自然摆" },
    @{ label = "run";   tip = "慢跑，绕电脑桌走小圈，手臂自然摆" }
)

for ($r = 1; $r -le $Reps; $r++) {
    foreach ($p in $plan) {
        Write-Host ""
        Write-Host "==============================================" -ForegroundColor Yellow
        Write-Host ("  第 {0}/{1} 轮  ->  {2}   ({3} 秒)" -f $r, $Reps, $p.label, $Seconds) -ForegroundColor Yellow
        Write-Host ("  动作：{0}" -f $p.tip) -ForegroundColor Yellow
        Write-Host "==============================================" -ForegroundColor Yellow
        for ($c = 5; $c -ge 1; $c--) {
            Write-Host ("  {0} 秒后开始..." -f $c)
            Start-Sleep -Seconds 1
        }
        Write-Host "  GO!" -ForegroundColor Green
        py pc/collect.py --port $Port --baud 115200 --label $p.label --seconds $Seconds
        if ($LASTEXITCODE -ne 0) { throw "collect failed for $($p.label)" }
        Write-Host "  本段完成，休息 20 秒" -ForegroundColor Cyan
        Start-Sleep -Seconds 20
    }
}

Write-Host ""
Write-Host "===== COLLECT DONE =====" -ForegroundColor Green
Get-ChildItem "$repo\data" -Recurse -Filter *.csv |
    Group-Object { $_.Directory.Name } |
    ForEach-Object { Write-Host ("  {0}: {1} 个文件" -f $_.Name, $_.Count) }
Write-Host ""
Write-Host "next: powershell -ExecutionPolicy Bypass -File D:\stm32\helios_task04\retrain.ps1"
