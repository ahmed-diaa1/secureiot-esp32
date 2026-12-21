@echo off
REM start the secure broker and keep a copy of the log for the alert watcher
cd /d "%~dp0.."
if not exist logs mkdir logs
powershell -NoProfile -Command "& 'C:\Program Files\mosquitto\mosquitto.exe' -c broker\mosquitto.conf -v 2>&1 | Tee-Object -FilePath logs\broker.log"
