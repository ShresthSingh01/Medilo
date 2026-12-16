$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== Medilo Fast Setup (Windows) ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "[1/3] Creating Python virtual environment (.venv)..."
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv venv .venv
    } else {
        python -m venv .venv
    }
}

Write-Host "[2/3] Installing Python dependencies..."
if (Get-Command uv -ErrorAction SilentlyContinue) {
    uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
} else {
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
}

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[INFO] Created .env from .env.example (add your GEMINI_API_KEY / MURF_API_KEY if using cloud mode)." -ForegroundColor Yellow
}

if (-not (Test-Path "frontend\dist\index.html")) {
    $NpmCmd = if (Get-Command npm.cmd -ErrorAction SilentlyContinue) { "npm.cmd" } elseif (Get-Command npm -ErrorAction SilentlyContinue) { "npm" } else { $null }
    if ($NpmCmd) {
        Write-Host "[3/3] Building React frontend..."
        Push-Location frontend
        & $NpmCmd install
        & $NpmCmd run build
        Pop-Location
    } else {
        Write-Host "[WARN] Node/npm not found and frontend\dist\index.html is missing." -ForegroundColor Yellow
    }
} else {
    Write-Host "[3/3] Pre-built frontend\dist found (skipping Node build)." -ForegroundColor Green
}

Write-Host "`nSetup complete! Run .\start_medilo.bat to launch Medilo." -ForegroundColor Green
