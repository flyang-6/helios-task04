param(
    [string]$Port = "COM4",
    [int]$Seconds = 90,
    [int]$Reps = 2,
    [string]$Classes = "still,walk,run",
    [string]$Repo = ""
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrEmpty($Repo)) {
    $Repo = Join-Path $env:USERPROFILE "Documents\deepseek-harness\default-workspace\helios-task04"
}
if (-not (Test-Path $Repo)) { throw "repo not found: $Repo" }
Set-Location $Repo

$planAll = @(
    @{ label = "still"; tip = "Hold the board STILL in your right hand. Do NOT put it on the desk." },
    @{ label = "walk";  tip = "Walk naturally in small circles around the laptop. Natural arm swing." },
    @{ label = "run";   tip = "Jog slowly in small circles around the laptop. Natural arm swing." }
)

$want = $Classes.Split(",") | ForEach-Object { $_.Trim().ToLower() }
$plan = $planAll | Where-Object { $want -contains $_.label }
if ($plan.Count -eq 0) { throw "no valid class in -Classes $Classes" }

Write-Host ("classes: " + (($plan | ForEach-Object { $_.label }) -join ", "))

for ($r = 1; $r -le $Reps; $r++) {
    foreach ($p in $plan) {
        Write-Host ""
        Write-Host "==========================================================" -ForegroundColor Yellow
        Write-Host ("  Round {0}/{1}   ->   {2}   ({3} s)" -f $r, $Reps, $p.label, $Seconds) -ForegroundColor Yellow
        Write-Host ("  ACTION: {0}" -f $p.tip) -ForegroundColor Yellow
        Write-Host "==========================================================" -ForegroundColor Yellow
        for ($c = 5; $c -ge 1; $c--) {
            Write-Host ("  starting in {0} ..." -f $c)
            Start-Sleep -Seconds 1
        }
        Write-Host "  GO!" -ForegroundColor Green

        py pc/collect.py --port $Port --baud 115200 --label $p.label --seconds $Seconds
        if ($LASTEXITCODE -ne 0) { throw "collect failed for $($p.label)" }

        Write-Host "  segment done. rest 20 s." -ForegroundColor Cyan
        Start-Sleep -Seconds 20
    }
}

Write-Host ""
Write-Host "===== COLLECT DONE =====" -ForegroundColor Green
Get-ChildItem (Join-Path $Repo "data") -Recurse -Filter *.csv |
    Group-Object { $_.Directory.Name } |
    ForEach-Object { Write-Host ("  {0}: {1} file(s)" -f $_.Name, $_.Count) }
Write-Host ""
Write-Host "Now tell the assistant: DONE"
