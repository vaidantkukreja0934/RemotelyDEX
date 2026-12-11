#!/usr/bin/env bash
# RemotelyDEX v1.0.3 — macOS Fresh Installer & LaunchAgent Setup
# Preserves existing data/accounts/database if present.
# Env overrides:
#   RDX_APP           (default ~/Library/Application Support/RemotelyDEX/app)
#   RDX_DATA          (default ~/Library/Application Support/RemotelyDEX/data)
#   RDX_PORT          (default 8770)
#   RDX_HOST          (default 127.0.0.1)
#   RDX_NO_LAUNCHD    (set to 1 in CI/test mode)
#   RDX_NO_VENV       (set to 1 to skip venv creation)
#   RDX_OFFLINE_TEST  (set to 1 in offline test mode)
set -u

BASE_SUPPORT="$HOME/Library/Application Support/RemotelyDEX"
APP="${RDX_APP:-$BASE_SUPPORT/app}"
DATA="${RDX_DATA:-$BASE_SUPPORT/data}"
PORT="${RDX_PORT:-8770}"
HOST="${RDX_HOST:-127.0.0.1}"
NO_LAUNCHD="${RDX_NO_LAUNCHD:-0}"

say() { printf '\n== %s\n' "$*"; }
die() { echo "FAILED: $*" >&2; exit 1; }

command -v python3 >/dev/null 2>&1 || die "python3 is required (Python 3.10+)."
PY_VER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo unknown)"
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || die "Python 3.10 or newer is required (found $PY_VER). Install via Homebrew (brew install python@3.12) or python.org and re-run. Nothing was installed."

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SRC_DIR="$REPO_ROOT/src"
[ -f "$SRC_DIR/server/app.py" ] || die "Could not locate RemotelyDEX src/server/app.py at $SRC_DIR"

say "Preparing directories (preserving existing data in $DATA)"
mkdir -p "$DATA"
chmod 700 "$DATA"

if [ -d "$APP/server" ]; then
    TS="$(date +%Y%m%d-%H%M%S)"
    BACKUP="$BASE_SUPPORT/backups/install-$TS"
    say "Backing up existing app to $BACKUP"
    mkdir -p "$BACKUP"
    cp -R "$APP/." "$BACKUP/" || die "backup failed"
fi

say "Installing RemotelyDEX v1.0.3 to $APP"
mkdir -p "$APP"
rm -rf "$APP/server" "$APP/relay" "$APP/web"
cp -R "$SRC_DIR/server" "$SRC_DIR/relay" "$SRC_DIR/web" "$SRC_DIR/requirements.txt" "$APP/" || die "install copy failed"

PY_BIN="$(command -v python3)"
if [ "${RDX_NO_VENV:-0}" != "1" ] && [ "${RDX_OFFLINE_TEST:-0}" != "1" ]; then
    say "Setting up isolated Python virtual environment"
    if [ ! -x "$APP/venv/bin/python3" ]; then
        python3 -m venv "$APP/venv" || die "Failed to create venv at $APP/venv"
    fi
    "$APP/venv/bin/python3" -m pip install -q --no-input -r "$APP/requirements.txt" || die "pip install failed"
    "$APP/venv/bin/python3" -c "import fastapi, uvicorn, wsproto, cryptography" || die "Required Python packages failed verification"
    PY_BIN="$APP/venv/bin/python3"
fi

PYTHONPATH="$APP" RDX_DATA="$DATA" "$PY_BIN" -m py_compile "$APP/server/app.py" "$APP/server/main.py" "$APP/relay/relay_server.py" || die "Python syntax validation failed"

SECRET_OUT="$(PYTHONPATH="$APP" RDX_DATA="$DATA" "$PY_BIN" -m server.app --show-setup-secret 2>&1 || true)"
if [ -n "$SECRET_OUT" ]; then
    echo "Setup secret: $SECRET_OUT"
fi

if [ "$NO_LAUNCHD" != "1" ]; then
    PLIST_DIR="$HOME/Library/LaunchAgents"
    PLIST="$PLIST_DIR/com.remotelydex.server.plist"
    mkdir -p "$PLIST_DIR"
    say "Installing LaunchAgent at $PLIST"
    cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.remotelydex.server</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PY_BIN</string>
        <string>-m</string>
        <string>server.app</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$APP</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONPATH</key>
        <string>$APP</string>
        <key>RDX_DATA</key>
        <string>$DATA</string>
        <key>RDX_HOST</key>
        <string>$HOST</string>
        <key>RDX_PORT</key>
        <string>$PORT</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>$DATA/remotelydex.log</string>
    <key>StandardErrorPath</key>
    <string>$DATA/remotelydex.err.log</string>
</dict>
</plist>
PLIST
    launchctl unload "$PLIST" >/dev/null 2>&1 || true
    launchctl load -w "$PLIST" || die "Failed to load LaunchAgent $PLIST"
    echo ""
    echo "RemotelyDEX v1.0.3 installed and running at http://$HOST:$PORT"
    echo "Note: For macOS remote desktop capture & input, grant Screen Recording and Accessibility permissions in System Settings -> Privacy & Security."
else
    echo "RemotelyDEX v1.0.3 installed to $APP (RDX_NO_LAUNCHD=1)"
fi
