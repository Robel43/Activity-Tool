@echo off
setlocal
cd /d "%~dp0"
set "HOST_PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%HOST_PYTHON%" set "HOST_PYTHON=python"
"%HOST_PYTHON%" tools\host_setup.py --runner-only %*
if errorlevel 1 (
  echo The runner needs attention. Review the message above.
  pause
  exit /b 1
)
