# RemotelyDEX v1.0.2 — Windows Fresh Installer & Scheduled Task Setup
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\dist\install-remotelydex.ps1
# Env overrides:
#   RDX_APP           (default %LOCALAPPDATA%\RemotelyDEX\app)
#   RDX_DATA          (default %LOCALAPPDATA%\RemotelyDEX\data)
#   RDX_PORT          (default 8770)
#   RDX_HOST          (default 127.0.0.1)
#   RDX_NO_TASK       (set to 1 in CI/test mode)
#   RDX_NO_VENV       (set to 1 to skip venv creation)
#   RDX_OFFLINE_TEST  (set to 1 in offline test mode)

$ErrorActionPreference = "Stop"

$AppDir  = if ($env:RDX_APP)  { $env:RDX_APP }  else { Join-Path $env:LOCALAPPDATA "RemotelyDEX\app" }
$DataDir = if ($env:RDX_DATA) { $env:RDX_DATA } else { Join-Path $env:LOCALAPPDATA "RemotelyDEX\data" }
$Port    = if ($env:RDX_PORT) { $env:RDX_PORT } else { "8770" }
$HostIp  = if ($env:RDX_HOST) { $env:RDX_HOST } else { "127.0.0.1" }
$NoTask  = ($env:RDX_NO_TASK -eq "1")
$NoVenv  = ($env:RDX_NO_VENV -eq "1")
$Offline = ($env:RDX_OFFLINE_TEST -eq "1")

function Write-Step($msg) { Write-Host "`n== $msg" -ForegroundColor Cyan }
function Fail-Exit($msg) { Write-Error "FAILED: $msg"; exit 1 }

# 1. Locate Python >= 3.10 before modifying any directory
$PyCmd = $null
foreach ($cand in @("py -3", "python", "python3")) {
    try {
        $parts = $cand -split " "
        $exe = $parts[0]
        $args = if ($parts.Count -gt 1) { $parts[1..($parts.Count-1)] } else { @() }
        $verOut = & $exe @args -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}'); sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $PyCmd = @{ Exe = $exe; Args = $args; Ver = ($verOut | Select-Object -First 1) }
            break
        }
    } catch {}
}
if (-not $PyCmd) {
    Fail-Exit "Python 3.10 or newer is required on Windows. Install Python 3.10+ from python.org or 'winget install Python.Python.3.12' and re-run. Nothing was installed."
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot  = Split-Path -Parent $ScriptDir
$SrcDir    = Join-Path $RepoRoot "src"
if (-not (Test-Path (Join-Path $SrcDir "server\app.py"))) {
    Fail-Exit "Could not locate RemotelyDEX src\server\app.py relative to installer ($SrcDir)."
}

Write-Step "Creating directories (preserving existing data in $DataDir)"
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null

# Restrict DATA directory permissions to current user via icacls
try {
    & icacls $DataDir /inheritance:r /grant:r "$($env:USERNAME):(OI)(CI)(F)" | Out-Null
} catch {}

# Backup existing app if present
if (Test-Path (Join-Path $AppDir "server")) {
    $Ts = Get-Date -Format "yyyyMMdd-HHmmss"
    $BackupDir = Join-Path (Split-Path -Parent $AppDir) "backups\install-$Ts"
    Write-Step "Backing up existing app to $BackupDir"
    New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
    Copy-Item -Recurse -Force (Join-Path $AppDir "server") $BackupDir
    if (Test-Path (Join-Path $AppDir "web")) { Copy-Item -Recurse -Force (Join-Path $AppDir "web") $BackupDir }
}

Write-Step "Installing RemotelyDEX v1.0.2 to $AppDir"
foreach ($sub in @("server", "relay", "web")) {
    $dst = Join-Path $AppDir $sub
    if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
    Copy-Item -Recurse -Force (Join-Path $SrcDir $sub) $dst
}
Copy-Item -Force (Join-Path $SrcDir "requirements.txt") (Join-Path $AppDir "requirements.txt")

$VenvPy = $null
if (-not $NoVenv -and -not $Offline) {
    Write-Step "Setting up isolated Python virtual environment"
    $VenvDir = Join-Path $AppDir "venv"
    $VenvPy  = Join-Path $VenvDir "Scripts\python.exe"
    if (-not (Test-Path $VenvPy)) {
        & $PyCmd.Exe @($PyCmd.Args) -m venv $VenvDir
        if ($LASTEXITCODE -ne 0) { Fail-Exit "Failed to create venv at $VenvDir" }
    }
    & $VenvPy -m pip install -q --no-input -r (Join-Path $AppDir "requirements.txt")
    if ($LASTEXITCODE -ne 0) { Fail-Exit "pip install failed" }
    & $VenvPy -c "import fastapi, uvicorn, wsproto, cryptography"
    if ($LASTEXITCODE -ne 0) { Fail-Exit "Required Python packages failed verification" }
} else {
    $VenvPy = (Get-Command $PyCmd.Exe).Source
}

$Env:PYTHONPATH = $AppDir
$Env:RDX_DATA   = $DataDir
$Env:RDX_HOST   = $HostIp
$Env:RDX_PORT   = $Port

Write-Step "Verifying application syntax and setup secret"
& $VenvPy -m py_compile (Join-Path $AppDir "server\app.py") (Join-Path $AppDir "server\main.py") (Join-Path $AppDir "relay\relay_server.py")
if ($LASTEXITCODE -ne 0) { Fail-Exit "Python syntax verification failed" }

$SecretOut = & $VenvPy -m server.app --show-setup-secret 2>&1
if ($LASTEXITCODE -eq 0 -and $SecretOut) {
    Write-Host "Setup secret: $SecretOut" -ForegroundColor Yellow
}

if (-not $NoTask) {
    Write-Step "Registering RemotelyDEX user logon Scheduled Task"
    $Launcher = Join-Path $AppDir "start-remotelydex.ps1"
    @"
`$env:PYTHONPATH = "$AppDir"
`$env:RDX_DATA   = "$DataDir"
`$env:RDX_HOST   = "$HostIp"
`$env:RDX_PORT   = "$Port"
Set-Location "$AppDir"
& "$VenvPy" -m server.app
"@ | Set-Content -Encoding UTF8 $Launcher

    $Action   = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Launcher`""
    $Trigger  = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName "RemotelyDEX" -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
    Start-ScheduledTask -TaskName "RemotelyDEX"
    Write-Host "RemotelyDEX Scheduled Task started. Open http://${HostIp}:${Port}" -ForegroundColor Green
} else {
    Write-Host "RemotelyDEX v1.0.2 installed to $AppDir (RDX_NO_TASK=1)" -ForegroundColor Green
}
