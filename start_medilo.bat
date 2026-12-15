@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   Starting Medilo (Unified Fast Launcher)
echo ============================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] First-time setup detected. Running setup.ps1 ...
    powershell -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
    if errorlevel 1 (
        pause
        exit /b 1
    )
)

if /I "%~1"=="--dev" (
    echo [DEV] Launching FastAPI (:5055) + Vite (:5185)...
    start "Medilo FastAPI Backend" cmd /k "cd /d "%~dp0" && .venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 5055 --reload"
    start "Medilo React Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"
    timeout /t 3 /nobreak >nul
    start "" "http://localhost:5185"
    exit /b 0
)

if exist "frontend\dist\index.html" (
    echo [INFO] Launching unified Medilo server on http://127.0.0.1:5055 ...
    start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:5055"
    .venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 5055
) else (
    echo [INFO] frontend\dist not built; starting dev servers...
    start "Medilo FastAPI Backend" cmd /k "cd /d "%~dp0" && .venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 5055 --reload"
    start "Medilo React Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"
    timeout /t 3 /nobreak >nul
    start "" "http://localhost:5185"
)
