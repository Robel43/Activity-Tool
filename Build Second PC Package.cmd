@echo off
setlocal
cd /d "%~dp0"
set "DOCKER_EXE=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe"
if not exist "%DOCKER_EXE%" set "DOCKER_EXE=docker"
set "HOST_PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%HOST_PYTHON%" set "HOST_PYTHON=python"
echo Building the complete second-PC package using Docker to read all models...
"%HOST_PYTHON%" tools\build_second_pc_package.py >data/local-ai-setup/transfer-install/second-pc-build.log 2>&1
if errorlevel 1 goto failed
type data\local-ai-setup\transfer-install\second-pc-build.log
echo Copy the entire completed folder to the other PC, then run SETUP.cmd there.
pause
exit /b 0
:failed
type data\local-ai-setup\transfer-install\second-pc-build.log
echo Your existing Activities and keys are unchanged.
pause
exit /b 1
