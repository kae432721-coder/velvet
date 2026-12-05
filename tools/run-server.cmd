@echo off
rem Runs the Velvet server. Started minimised by Start-Velvet.bat.
cd /d "%~dp0.."
title Velvet server - close this window to stop Velvet
if not defined VELVET_HOST set "VELVET_HOST=127.0.0.1"
"%~dp0..\venv\Scripts\python.exe" -m uvicorn backend.main:app --host %VELVET_HOST% --port 8000 > "%~dp0..\velvet.log" 2>&1
if errorlevel 1 (
  echo.
  echo Velvet stopped with an error:
  echo.
  type "%~dp0..\velvet.log"
  echo.
  pause
)
