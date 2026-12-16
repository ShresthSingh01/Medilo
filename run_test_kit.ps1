param(
    [switch]$LiveCloud
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$PythonExe = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

Write-Host "=== Medilo Full Test Kit ===" -ForegroundColor Cyan

Write-Host "`n[1/5] Running Backend Pytest Suite (isolated DB & edge cases)..." -ForegroundColor Yellow
if ($LiveCloud) {
    & $PythonExe -m pytest tests/ -v --live-cloud
} else {
    & $PythonExe -m pytest tests/ -v
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "`n[2/5] Running Frontend Lint (oxlint)..." -ForegroundColor Yellow
Push-Location frontend
npm run lint
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }

Write-Host "`n[3/5] Running Frontend UI & Offline Cache Tests (vitest)..." -ForegroundColor Yellow
npm test
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }

Write-Host "`n[4/5] Running Frontend Typecheck & Production Build..." -ForegroundColor Yellow
npm run build
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
Pop-Location

Write-Host "`n[5/5] Running Live Uvicorn TCP End-to-End Smoke Test..." -ForegroundColor Yellow
if ($LiveCloud) {
    & $PythonExe scripts\smoke_live.py --live-cloud
} else {
    & $PythonExe scripts\smoke_live.py
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "`n[ALL PASS] Every Medilo Test Kit stage passed cleanly." -ForegroundColor Green
