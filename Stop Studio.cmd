@echo off
setlocal
cd /d "%~dp0"
docker compose stop
echo Studio stopped. Your data folder has been kept.
pause
