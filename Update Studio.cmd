@echo off
setlocal
cd /d "%~dp0"
set "HOST_PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%HOST_PYTHON%" set "HOST_PYTHON=python"
echo Updating app code using your existing local AI runtime. No AI packages or models are downloaded.
"%HOST_PYTHON%" tools\code_only_update.py
if errorlevel 1 goto failed
if /I not "%~1"=="--no-pause" pause
exit /b 0
:failed
echo The update stopped. Review the message above. Existing data has been kept.
if /I not "%~1"=="--no-pause" pause
exit /b 1
