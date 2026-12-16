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
        echo.
        echo [ERROR] Setup failed. Fix the issue above and try again.
        pause
        exit /b 1
    )
)

if not exist ".env" if exist ".env.example" (
    copy /Y ".env.example" ".env" >nul
    echo [INFO] Created .env from .env.example.
)

.venv\Scripts\python.exe -c "import socket, sys; s = socket.socket(); s.settimeout(0.5); r = s.connect_ex(('127.0.0.1', 5055)); s.close(); sys.exit(1 if r == 0 else 0)"
if errorlevel 1 (
    echo [ERROR] Port 5055 is already in use by another process:
    for /f "tokens=5" %%P in ('netstat -ano ^| findstr /C:":5055 " ^| findstr "LISTENING"') do (
        echo         PID %%P is listening on port 5055.
    )
    echo         Close the existing server on port 5055 and run start_medilo.bat again.
    echo.
    pause
    exit /b 1
)

if /I "%~1"=="--dev" goto start_dev

if exist "frontend\dist\index.html" (
    echo [INFO] Launching unified Medilo server on http://127.0.0.1:5055 ...
    start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:5055"
    .venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 5055
    if errorlevel 1 (
        echo.
        echo [ERROR] Medilo backend exited with an error.
        pause
        exit /b 1
    )
    exit /b 0
)

echo [INFO] frontend\dist not built; starting dev servers...

:start_dev
where npm.cmd >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js / npm.cmd was not found on PATH, and frontend\dist\index.html is missing.
    echo         Install Node.js 18+ or build frontend\dist first.
    pause
    exit /b 1
)

if not exist "frontend\node_modules" (
    echo [INFO] Installing frontend dependencies...
    pushd "%~dp0frontend"
    call npm.cmd install
    if errorlevel 1 (
        popd
        echo.
        echo [ERROR] Frontend npm install failed.
        pause
        exit /b 1
    )
    popd
)

echo [DEV] Launching FastAPI (:5055) + Vite (:5185)...
start "Medilo FastAPI Backend" /D "%~dp0" cmd /k ".venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 5055 --reload"
start "Medilo React Frontend" /D "%~dp0frontend" cmd /k "npm.cmd run dev"
timeout /t 3 /nobreak >nul
start "" "http://localhost:5185"
exit /b 0
