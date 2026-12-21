@echo off
cd /d "%~dp0.."
python scripts\ota_server.py %*
pause
