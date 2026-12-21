@echo off
REM double-click wrapper for gen-certs.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0gen-certs.ps1" %*
echo.
pause
