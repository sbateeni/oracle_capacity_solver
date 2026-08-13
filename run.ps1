# Same as run.bat. Usage: .\run.ps1 [--private-key .\your.key]
# Or from PowerShell without .\ for the batch file: cmd /c run.bat ...
$ErrorActionPreference = "Continue"
Set-Location -LiteralPath $PSScriptRoot

if (Test-Path -LiteralPath ".\.venv\Scripts\python.exe") {
    $py = ".\.venv\Scripts\python.exe"
} else {
    $py = "python"
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Oracle ARM capacity (retry every 60s via Python)" -ForegroundColor Cyan
Write-Host "  Python: $py" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

$script = Join-Path $PSScriptRoot "oci_arm_capacity_windows.py"
& $py $script --retry-every-60 @args
$exitCode = $LASTEXITCODE

Write-Host ""
if ($exitCode -eq 0) {
    Write-Host "************************************************************" -ForegroundColor Green
    Write-Host "*   SUCCESS" -ForegroundColor Green
    Write-Host "*   Check Oracle Console - Compute - Instances" -ForegroundColor Green
    Write-Host "************************************************************" -ForegroundColor Green
    [console]::beep(800, 200)
} else {
    Write-Host "************************************************************" -ForegroundColor Yellow
    Write-Host "*   STOPPED without success. Exit code: $exitCode" -ForegroundColor Yellow
    Write-Host "************************************************************" -ForegroundColor Yellow
}

Read-Host "`nPress Enter to close"
exit $exitCode
