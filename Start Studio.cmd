@echo off
setlocal
cd /d "%~dp0"
set "ACTIVITY_HOST_DATA=%~dp0data"
if not defined STUDIO_PORT set "STUDIO_PORT=8765"
where docker >nul 2>nul
if errorlevel 1 (
  echo Docker Desktop is required. Install it and start its Linux containers engine first.
  pause
  exit /b 1
)
docker image inspect activity-studio-studio:latest >nul 2>nul
if errorlevel 1 (
  docker compose up -d --build studio
) else (
  docker compose up -d --no-build studio
)
if errorlevel 1 (
  echo Studio could not start. Check that Docker Desktop is running.
  pause
  exit /b 1
)
start "" "http://localhost:%STUDIO_PORT%"
echo Activity Studio is running at http://localhost:%STUDIO_PORT%
exit /b 0
