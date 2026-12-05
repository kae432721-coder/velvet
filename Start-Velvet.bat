@echo off
cd /d "%~dp0"
start /b "" "%~dp0venv\Scripts\pythonw.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
timeout /t 2 /nobreak >nul
start msedge --app=http://127.0.0.1:8000
