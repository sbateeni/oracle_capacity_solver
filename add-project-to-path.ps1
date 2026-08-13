# Adds this project folder to the user PATH (run once).
# Then open a new PowerShell window; you can run: run.bat (no .\ if PATH includes this folder).
# To undo: Windows Settings - Environment variables - Path - remove this folder.

$ErrorActionPreference = "Stop"
$dir = (Resolve-Path -LiteralPath $PSScriptRoot).Path.TrimEnd("\")
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ([string]::IsNullOrEmpty($userPath)) { $userPath = "" }

$already = $false
foreach ($p in ($userPath -split ";")) {
    if ([string]::IsNullOrWhiteSpace($p)) { continue }
    $t = $p.Trim().TrimEnd("\")
    if ($t -eq $dir) { $already = $true; break }
    try {
        if ((Resolve-Path -LiteralPath $p.Trim()).Path.TrimEnd("\") -eq $dir) {
            $already = $true
            break
        }
    } catch { }
}
if ($already) {
    Write-Host "Folder is already on user PATH:" -ForegroundColor Yellow
    Write-Host "  $dir"
    exit 0
}

$newPath = if ([string]::IsNullOrWhiteSpace($userPath)) { $dir } else { "$userPath;$dir" }
[Environment]::SetEnvironmentVariable("Path", $newPath, "User")
$env:Path = "$env:Path;$dir"

Write-Host "Added folder to user PATH:" -ForegroundColor Green
Write-Host "  $dir"
Write-Host ""
Write-Host "Open a new PowerShell, then from any folder:" -ForegroundColor Cyan
Write-Host "  run.bat --private-key `"$dir\ssh-key-2026-04-12.key`""
Write-Host ""
Write-Host "Or from inside this project folder (no .\ before run.bat):" -ForegroundColor Cyan
Write-Host "  cmd /c run.bat --private-key .\ssh-key-2026-04-12.key"
