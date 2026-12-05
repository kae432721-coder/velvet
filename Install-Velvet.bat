@echo off
rem Double-click to install Velvet on this computer (or to repair / update its packages).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install.ps1"
echo.
pause
