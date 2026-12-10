# RemotelyDEX v1.0.2 — Windows Transactional In-Place Upgrader (with rollback)
# Preserves %LOCALAPPDATA%\RemotelyDEX\data (database, accounts, keys, settings).

$ErrorActionPreference = "Stop"

$AppDir  = if ($env:RDX_APP)  { $env:RDX_APP }  else { Join-Path $env:LOCALAPPDATA "RemotelyDEX\app" }
$DataDir = if ($env:RDX_DATA) { $env:RDX_DATA } else { Join-Path $env:LOCALAPPDATA "RemotelyDEX\data" }
$NoTask  = ($env:RDX_NO_TASK -eq "1")
$NoVenv  = ($env:RDX_NO_VENV -eq "1")
$Offline = ($env:RDX_OFFLINE_TEST -eq "1")

function Write-Step($msg) { Write-Host "`n== $msg" -ForegroundColor Cyan }
function Fail-Exit($msg) { Write-Error "FAILED: $msg"; exit 1 }

if (-not (Test-Path (Join-Path $AppDir "server\app.py"))) {
    Fail-Exit "Existing RemotelyDEX installation not found at $AppDir"
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot  = Split-Path -Parent $ScriptDir
$SrcDir    = Join-Path $RepoRoot "src"
if (-not (Test-Path (Join-Path $SrcDir "server\app.py"))) {
    Fail-Exit "Source directory not found at $SrcDir"
}

$Ts = Get-Date -Format "yyyyMMdd-HHmmss"
$BackupDir = Join-Path (Split-Path -Parent $AppDir) "backups\upgrade-$Ts"
Write-Step "Backing up app and database to $BackupDir"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
Copy-Item -Recurse -Force (Join-Path $AppDir "server") $BackupDir
if (Test-Path (Join-Path $AppDir "web")) { Copy-Item -Recurse -Force (Join-Path $AppDir "web") $BackupDir }

$DbFile = Join-Path $DataDir "remotelydex.db"
if (Test-Path $DbFile) {
    Copy-Item -Force $DbFile (Join-Path $BackupDir "remotelydex.db.bak")
}

if (-not $NoTask) {
    try { Stop-ScheduledTask -TaskName "RemotelyDEX" -ErrorAction SilentlyContinue } catch {}
}

try {
    Write-Step "Staging and applying v1.0.2 update"
    foreach ($sub in @("server", "relay", "web")) {
        $dst = Join-Path $AppDir $sub
        if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
        Copy-Item -Recurse -Force (Join-Path $SrcDir $sub) $dst
    }
    Copy-Item -Force (Join-Path $SrcDir "requirements.txt") (Join-Path $AppDir "requirements.txt")

    $VenvPy = Join-Path $AppDir "venv\Scripts\python.exe"
    if ((Test-Path $VenvPy) -and (-not $NoVenv) -and (-not $Offline)) {
        & $VenvPy -m pip install -q --no-input -r (Join-Path $AppDir "requirements.txt")
        if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }
    } else {
        $VenvPy = (Get-Command python).Source
    }

    & $VenvPy -m py_compile (Join-Path $AppDir "server\app.py") (Join-Path $AppDir "server\main.py") (Join-Path $AppDir "relay\relay_server.py")
    if ($LASTEXITCODE -ne 0) { throw "Python syntax verification failed" }

    if (-not $NoTask) {
        Start-ScheduledTask -TaskName "RemotelyDEX"
    }
    Write-Host "RemotelyDEX upgraded to v1.0.2 cleanly." -ForegroundColor Green
} catch {
    Write-Warning "Upgrade failed ($_); rolling back from $BackupDir"
    foreach ($sub in @("server", "web")) {
        $bak = Join-Path $BackupDir $sub
        $dst = Join-Path $AppDir $sub
        if (Test-Path $bak) {
            if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
            Copy-Item -Recurse -Force $bak $dst
        }
    }
    if (-not $NoTask) {
        try { Start-ScheduledTask -TaskName "RemotelyDEX" -ErrorAction SilentlyContinue } catch {}
    }
    Fail-Exit "Upgrade rolled back after error: $_"
}
