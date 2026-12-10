@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   Starting Medilo (FastAPI + React 3D UI)
echo ============================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment not found at .venv\Scripts\python.exe
    echo Run: python -m venv .venv ^&^& .venv\Scripts\pip.exe install -r requirements.txt
    pause
    exit /b 1
)

if not exist "frontend\node_modules" (
    echo [INFO] Installing frontend dependencies...
    pushd frontend
    call npm install
    popd
)

echo [1/2] Launching FastAPI Backend on http://127.0.0.1:5000 ...
start "Medilo FastAPI Backend" cmd /k "cd /d "%~dp0" && .venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 5000 --reload"

echo [2/2] Launching React Vite Frontend on http://localhost:5173 ...
start "Medilo React Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

timeout /t 3 /nobreak >nul
start "" "http://localhost:5173"

echo.
echo Medilo is starting! Two terminal windows have been opened.
echo Close those windows to stop the servers.
