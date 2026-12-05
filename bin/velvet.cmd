@echo off
rem "velvet" command for Command Prompt and PowerShell. Runs tools\velvet.ps1 without needing to
rem change PowerShell's script policy. Installed on your PATH by tools\install-velvet-command.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\tools\velvet.ps1" %*
exit /b %errorlevel%
