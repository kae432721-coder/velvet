@echo off
setlocal
cd /d "%~dp0"
title Velvet
set "PY=%~dp0venv\Scripts\python.exe"
set "URL=http://127.0.0.1:8000"

rem "Start-Velvet.bat phone" (or Start-Velvet-Phone.bat) lets phones on your Wi-Fi use Velvet, with a password.
set "VELVET_HOST=127.0.0.1"
set "VELVET_LAN="
if /i "%~1"=="phone" (
  set "VELVET_HOST=0.0.0.0"
  set "VELVET_LAN=1"
  echo Phone mode: other devices on your Wi-Fi can open Velvet after logging in.
  echo If Windows asks whether Python may use private networks, choose Allow.
  echo.
)

if not exist "%PY%" (
  echo Velvet can't start: there is no Python environment in "%~dp0venv".
  echo.
  echo Set it up once with:
  echo     python -m venv venv
  echo     venv\Scripts\pip install -r requirements.txt
  echo.
  pause
  exit /b 1
)

rem Already running? Then just open the app window.
call :is_up && (
  if defined VELVET_LAN (
    echo Velvet is already running in normal mode. To switch to phone mode, close the
    echo "Velvet server" window in the taskbar, then start Start-Velvet-Phone.bat again.
    echo.
    pause
  )
  goto open
)

rem Start the server in its own minimised window (see tools\run-server.cmd).
rem Output goes to velvet.log; if the server stops with an error, that window shows it.
start "Velvet server" /min cmd /c "%~dp0tools\run-server.cmd"

echo Starting Velvet...
for /l %%i in (1,1,30) do (
  call :is_up && goto open
  timeout /t 1 /nobreak >nul
)
echo.
echo Velvet didn't start within 30 seconds. Here is the server log:
echo.
type "%~dp0velvet.log"
echo.
pause
exit /b 1

:open
start "" msedge --app=%URL%
exit /b 0

:is_up
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing '%URL%/api/health' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1
exit /b %errorlevel%
