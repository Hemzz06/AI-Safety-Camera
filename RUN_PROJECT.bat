@echo off
setlocal
cd /d "%~dp0"

echo Starting AI Safety Camera backend...
start "AI Safety Camera - Backend" cmd /k "cd /d %~dp0backend && python -m uvicorn app.main:app --port 8001"

echo Starting AI Safety Camera frontend...
start "AI Safety Camera - Frontend" cmd /k "cd /d %~dp0frontend && npm run dev -- --host 127.0.0.1"

echo Waiting for the dashboard...
timeout /t 5 /nobreak >nul
start "" "http://127.0.0.1:5173"

echo.
echo Dashboard: http://127.0.0.1:5173
echo Keep both terminal windows open during the presentation.
pause
