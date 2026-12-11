#!/usr/bin/env bash
# RemotelyDEX v1.0.3 — macOS Transactional In-Place Upgrader (with rollback)
# Preserves ~/Library/Application Support/RemotelyDEX/data.
set -u

BASE_SUPPORT="$HOME/Library/Application Support/RemotelyDEX"
APP="${RDX_APP:-$BASE_SUPPORT/app}"
DATA="${RDX_DATA:-$BASE_SUPPORT/data}"
NO_LAUNCHD="${RDX_NO_LAUNCHD:-0}"
PLIST="$HOME/Library/LaunchAgents/com.remotelydex.server.plist"

say() { printf '\n== %s\n' "$*"; }
die() { echo "FAILED: $*" >&2; exit 1; }

[ -d "$APP/server" ] && [ -d "$APP/web" ] || die "Existing RemotelyDEX installation not found at $APP"
command -v python3 >/dev/null 2>&1 || die "python3 is required (Python 3.10+)"
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || die "Python 3.10 or newer is required"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SRC_DIR="$REPO_ROOT/src"
[ -f "$SRC_DIR/server/app.py" ] || die "Source directory not found at $SRC_DIR"

TS="$(date +%Y%m%d-%H%M%S)"
BACKUP="$BASE_SUPPORT/backups/upgrade-$TS"
say "Backing up app and database to $BACKUP"
mkdir -p "$BACKUP"
cp -R "$APP/server" "$APP/web" "$BACKUP/" || die "backup failed"
if [ -f "$DATA/remotelydex.db" ]; then
    cp "$DATA/remotelydex.db" "$BACKUP/remotelydex.db.bak" || die "db backup failed"
fi

if [ "$NO_LAUNCHD" != "1" ] && [ -f "$PLIST" ]; then
    launchctl unload "$PLIST" >/dev/null 2>&1 || true
fi

rollback() {
    say "Upgrade failed; rolling back from $BACKUP"
    rm -rf "$APP/server" "$APP/web"
    cp -R "$BACKUP/server" "$BACKUP/web" "$APP/" || true
    if [ "$NO_LAUNCHD" != "1" ] && [ -f "$PLIST" ]; then
        launchctl load -w "$PLIST" >/dev/null 2>&1 || true
    fi
    die "$1"
}

say "Applying v1.0.3 update"
rm -rf "$APP/server" "$APP/relay" "$APP/web"
cp -R "$SRC_DIR/server" "$SRC_DIR/relay" "$SRC_DIR/web" "$SRC_DIR/requirements.txt" "$APP/" || rollback "copy failed"

PY_BIN="$(command -v python3)"
if [ -x "$APP/venv/bin/python3" ] && [ "${RDX_NO_VENV:-0}" != "1" ] && [ "${RDX_OFFLINE_TEST:-0}" != "1" ]; then
    "$APP/venv/bin/python3" -m pip install -q --no-input -r "$APP/requirements.txt" || rollback "pip upgrade failed"
    PY_BIN="$APP/venv/bin/python3"
fi

"$PY_BIN" -m py_compile "$APP/server/app.py" "$APP/server/main.py" "$APP/relay/relay_server.py" || rollback "syntax validation failed"

if [ "$NO_LAUNCHD" != "1" ] && [ -f "$PLIST" ]; then
    launchctl load -w "$PLIST" || rollback "LaunchAgent reload failed"
fi

echo "RemotelyDEX upgraded to v1.0.3 cleanly."
