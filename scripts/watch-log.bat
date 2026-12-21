@echo off
REM set your bot token and chat id here, or pass them on the command line
cd /d "%~dp0.."
python scripts\watch_broker_log.py --log logs\broker.log %*
pause
