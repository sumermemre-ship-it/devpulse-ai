@echo off
title DevPulse AI - iOS Haber Sunucusu
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Sanal ortam bulunamadi. Lutfen once kurulumu tamamlayin.
    pause
    exit /b 1
)
echo DevPulse AI baslatiliyor: http://localhost:8000
".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
pause
