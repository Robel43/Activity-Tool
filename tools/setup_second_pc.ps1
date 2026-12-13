param([switch]$StartOnly)
$ErrorActionPreference = 'Stop'
$studioRoot = Split-Path $PSScriptRoot -Parent
$packageRoot = Split-Path $studioRoot -Parent
Set-Location -LiteralPath $studioRoot
function Refresh-SetupPath { $env:PATH = [Environment]::GetEnvironmentVariable('PATH','Machine') + ';' + [Environment]::GetEnvironmentVariable('PATH','User') + ';' + "$env:APPDATA\npm" }
function Install-Requirement([string]$Id) {
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) { throw "Install Microsoft App Installer (WinGet) from Microsoft Store, then rerun SETUP.cmd." }
    & winget.exe install --exact --id $Id --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "$Id installation needs attention. Finish its installer, restart if requested, then rerun SETUP.cmd." }
    Refresh-SetupPath
}
function Find-Docker {
    $found = Get-Command docker.exe -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    foreach ($candidate in @("$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe", "$env:ProgramFiles\Docker\Docker\resources\bin\docker.exe")) { if (Test-Path -LiteralPath $candidate) { return $candidate } }
    return $null
}
function Find-Python {
    foreach ($candidate in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "$env:ProgramFiles\Python312\python.exe", "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe")) { if (Test-Path -LiteralPath $candidate) { return $candidate } }
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) { $result = & $py.Source -3.12 -c 'import sys; print(sys.executable)' 2>$null; if ($LASTEXITCODE -eq 0 -and $result -and (Test-Path -LiteralPath $result)) { return $result } }
    return $null
}
try {
    Write-Host 'Activity Studio setup - keeps all existing app/data files.'
    Refresh-SetupPath
    $pythonExe = Find-Python
    if (-not $pythonExe) { Install-Requirement 'Python.Python.3.12'; $pythonExe = Find-Python }
    if (-not $pythonExe) { throw 'Python 3.12 was installed. Reopen SETUP.cmd to finish.' }
    $dockerExe = Find-Docker
    if (-not $dockerExe) { Install-Requirement 'Docker.DockerDesktop'; $dockerExe = Find-Docker }
    if (-not $dockerExe) { throw 'Finish Docker Desktop installation, then rerun SETUP.cmd.' }
    $env:DOCKER_EXE = $dockerExe
    & $pythonExe tools/start_docker_runtime.py
    if ($LASTEXITCODE -ne 0) { throw 'Open Docker Desktop and finish its first-run or WSL setup. Restart Windows if requested, then rerun SETUP.cmd.' }
    $ErrorActionPreference = 'Continue'
    $existing = & $dockerExe inspect activity-studio-studio-1 --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' 2>$null
    $inspectCode = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($inspectCode -eq 0 -and $existing -and $existing.TrimEnd('\','/') -ine $studioRoot.TrimEnd('\','/')) { throw 'Another Activity Studio installation already uses this Docker service. Open that installation; its data has been kept.' }
    $marker = Join-Path $studioRoot 'data/second-pc-setup.json'
    $ErrorActionPreference = 'Continue'
    & $dockerExe image inspect activity-studio-studio:latest --format '{{.Id}}' >$null 2>$null
    $imageMissing = $LASTEXITCODE -ne 0
    $ErrorActionPreference = 'Stop'
    if (-not (Test-Path -LiteralPath $marker) -or $imageMissing) {
        Write-Host 'Verifying the included app, AI runtime and local models...'
        & $pythonExe tools/verify_second_pc_package.py $packageRoot
        if ($LASTEXITCODE -ne 0) { throw 'Package verification failed. Copy the complete original installer folder again.' }
        & $pythonExe tools/restore_packaged_models.py (Join-Path $packageRoot 'runtime/models.tar') (Join-Path $studioRoot 'data/models')
        if ($LASTEXITCODE -ne 0) { throw 'Model restoration needs attention. Existing data has been kept.' }
        Write-Host 'Loading the included runtime (no AI dependency downloads)...'
        & $dockerExe load --input (Join-Path $packageRoot 'runtime/activity-studio-image.tar')
        if ($LASTEXITCODE -ne 0) { throw 'Docker could not load the included runtime. Check disk space and rerun SETUP.cmd.' }
        & $dockerExe image tag activity-studio-portable:1.21 activity-studio-studio:latest
        if ($LASTEXITCODE -ne 0) { throw 'Docker could not prepare the installed runtime.' }
    }
    $env:ACTIVITY_HOST_DATA = Join-Path $studioRoot 'data'
    $prefs = Join-Path $studioRoot 'data/settings.json'
    if (-not (Test-Path -LiteralPath $prefs) -and (Test-Path -LiteralPath 'installation-defaults.json')) { Copy-Item -LiteralPath 'installation-defaults.json' -Destination $prefs }
    & $dockerExe compose up -d --no-build studio
    if ($LASTEXITCODE -ne 0) { throw 'Studio could not start. Check Docker Desktop, then rerun SETUP.cmd.' }
    $deadline = (Get-Date).AddMinutes(3)
    $state = $null
    while ((Get-Date) -lt $deadline) {
        try { $state = Invoke-RestMethod 'http://127.0.0.1:8765/api/state' -TimeoutSec 10; break } catch { Start-Sleep -Seconds 2 }
    }
    if (-not $state -or -not $state.localVoice.available) { throw 'The app or local Kokoro models are not ready. Keep app/data and rerun SETUP.cmd; check Docker Desktop if this repeats.' }
    # Reuse Codex desktop if installed; otherwise install the official CLI.
    $codexPackage = Get-AppxPackage -Name OpenAI.Codex -ErrorAction SilentlyContinue
    if (-not (Get-Command codex.cmd -ErrorAction SilentlyContinue) -and -not (Get-Command codex.exe -ErrorAction SilentlyContinue) -and -not $codexPackage) {
        if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { Install-Requirement 'OpenJS.NodeJS.LTS' }
        & npm.cmd install -g '@openai/codex'
        if ($LASTEXITCODE -ne 0) { throw 'Codex CLI installation needs internet. Rerun SETUP.cmd when connected.' }
        Refresh-SetupPath
    }
    & $pythonExe tools/cli_autostart.py
    if ($LASTEXITCODE -ne 0) { throw 'Complete ChatGPT sign-in when prompted, then rerun SETUP.cmd.' }
    @{version='1.21';installed=(Get-Date).ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath $marker -Encoding UTF8
    Start-Process 'http://127.0.0.1:8765'
    Write-Host 'Ready. Use START.cmd next time. Your projects and keys stay in app/data.'
    exit 0
} catch { Write-Host $_.Exception.Message -ForegroundColor Yellow; exit 1 }
