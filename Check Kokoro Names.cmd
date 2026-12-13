@echo off
setlocal
cd /d "%~dp0"
set "DOCKER_EXE=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe"
if not exist "%DOCKER_EXE%" set "DOCKER_EXE=docker"
"%DOCKER_EXE%" compose exec -T studio python - <tools/diagnose_kokoro_names.py >data/local-ai-setup/kokoro-pronunciation-diagnostic.log 2>&1
if errorlevel 1 goto failed
echo Pronunciation diagnostic complete. Existing recordings were not changed.
pause
exit /b 0
:failed
echo Diagnostic needs attention. No recordings were changed.
pause
exit /b 1
