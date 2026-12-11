#!/usr/bin/env python3
"""Build self-extracting transactional fresh installer for RemotelyDEX v1.0.3."""
import base64
import hashlib
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
DIST = ROOT / "dist"
DIST.mkdir(parents=True, exist_ok=True)
OUT = DIST / "install-remotelydex.sh"

payload = subprocess.run(
    ["tar", "czf", "-", "server", "relay", "web", "requirements.txt"],
    cwd=SRC,
    capture_output=True,
    check=True,
).stdout
archive_hash = hashlib.sha256(payload).hexdigest()
b64 = base64.b64encode(payload).decode()

preamble = f'''#!/usr/bin/env bash
# RemotelyDEX v1.0.3 — Transactional Fresh Installer & Service Setup
# Preserves existing data/accounts/database if present. Rolls back on failure.
# Env overrides:
#   RDX_APP         (default ~/.local/share/remotelydex/app)
#   RDX_DATA        (default ~/.local/share/remotelydex/data)
#   RDX_PORT        (default 8770)
#   RDX_HOST        (default 127.0.0.1)
#   RDX_NO_SYSTEMD  (set to 1 in test/container mode)
set -u

APP="${{RDX_APP:-$HOME/.local/share/remotelydex/app}}"
DATA="${{RDX_DATA:-$HOME/.local/share/remotelydex/data}}"
PORT="${{RDX_PORT:-8770}}"
HOST="${{RDX_HOST:-127.0.0.1}}"
NO_SYS="${{RDX_NO_SYSTEMD:-0}}"
ARCHIVE_WANT="{archive_hash}"

say() {{ printf '\\n== %s\\n' "$*"; }}
die() {{ echo "FAILED: $*" >&2; exit 1; }}

command -v python3 >/dev/null 2>&1 || die "python3 is required"

# Preflight BEFORE creating or modifying any installation directory:
PY_VER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo unknown)"
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || die "Python 3.10 or newer is required (found $PY_VER). RemotelyDEX's pinned dependencies (e.g. FastAPI) need Python >= 3.10. Install a newer Python (e.g. sudo apt install python3.10 python3.10-venv, or your distro equivalent) and re-run. Nothing was installed."
if [ "${{RDX_NO_VENV:-0}}" != "1" ] && [ "${{RDX_OFFLINE_TEST:-0}}" != "1" ]; then
    python3 -m venv --help >/dev/null 2>&1 || die "python3-venv is required but unavailable for Python $PY_VER (try: sudo apt install python3-venv). Nothing was installed."
    python3 -c "import ensurepip" >/dev/null 2>&1 || die "pip (ensurepip) is unavailable for Python $PY_VER, so the virtualenv could not be created (try: sudo apt install python3-venv python3-pip-whl). Nothing was installed."
fi

STAGE="$(mktemp -d "${{TMPDIR:-/tmp}}/rdx-install-XXXXXX")" || die "cannot create staging dir"
trap 'rm -rf "$STAGE"' EXIT

say "Verifying installer archive checksum"
ARCHIVE_GOT="$(sed -n '/^__PAYLOAD__$/,$p' "$0" | tail -n +2 | base64 -d | sha256sum | cut -d' ' -f1)"
[ "$ARCHIVE_GOT" = "$ARCHIVE_WANT" ] || die "archive checksum mismatch"

say "Extracting and validating staged application"
sed -n '/^__PAYLOAD__$/,$p' "$0" | tail -n +2 | base64 -d | gunzip -c | tar x -C "$STAGE" || die "extract failed"
python3 -m py_compile "$STAGE/server/app.py" "$STAGE/server/main.py" "$STAGE/relay/relay_server.py" || die "staged python validation failed"

mkdir -p "$DATA"
chmod 700 "$DATA"

BACKUP=""
if [ -d "$APP/server" ]; then
    TS="$(date +%Y%m%d-%H%M%S)"
    BACKUP="$HOME/.local/share/remotelydex/backups/install-$TS"
    say "Backing up existing installation to $BACKUP"
    mkdir -p "$BACKUP"
    cp -a "$APP/." "$BACKUP/" || die "backup failed"
fi

say "Installing RemotelyDEX to $APP"
mkdir -p "$APP"
rm -rf "$APP/server" "$APP/relay" "$APP/web"
if ! cp -a "$STAGE/server" "$STAGE/relay" "$STAGE/web" "$STAGE/requirements.txt" "$APP/"; then
    if [ -n "$BACKUP" ] && [ -d "$BACKUP" ]; then
        cp -a "$BACKUP/." "$APP/"
    fi
    die "install copy failed (rolled back)"
fi


PY_BIN="$(command -v python3)"
if [ "${{RDX_NO_VENV:-0}}" != "1" ] && [ "${{RDX_OFFLINE_TEST:-0}}" != "1" ]; then
    python3 -m venv --help >/dev/null 2>&1 || die "python3-venv is required (sudo apt install python3-venv)"
    if [ ! -x "$APP/venv/bin/python3" ]; then
        python3 -m venv "$APP/venv" || die "Failed to create virtual environment at $APP/venv"
    fi
    "$APP/venv/bin/python3" -m pip install -q --no-input -r "$APP/requirements.txt" || die "Failed to install Python dependencies from requirements.txt"
    "$APP/venv/bin/python3" -c "import fastapi, uvicorn, wsproto, cryptography" || die "Required Python packages failed verification inside $APP/venv"
    PY_BIN="$APP/venv/bin/python3"
elif [ "${{RDX_NO_VENV:-0}}" != "1" ]; then
    say "Offline test mode: using preinstalled Python runtime"
fi
"$PY_BIN" -c "import fastapi, uvicorn, wsproto, cryptography" >/dev/null 2>&1 || die "Missing Python runtime dependencies (fastapi, uvicorn, wsproto, cryptography)"

if [ "$NO_SYS" != "1" ] && command -v systemctl >/dev/null 2>&1; then
    UNIT_DIR="$HOME/.config/systemd/user"
    mkdir -p "$UNIT_DIR"
    cat > "$UNIT_DIR/remotelydex.service" <<UNIT
[Unit]
Description=RemotelyDEX Remote Computer Access
After=network.target

[Service]
Type=simple
Environment=RDX_HOST=$HOST
Environment=RDX_PORT=$PORT
Environment=RDX_DATA=$DATA
ExecStart=$PY_BIN $APP/server/app.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
UNIT
    systemctl --user daemon-reload || die "systemctl --user daemon-reload failed"
    systemctl --user enable --now remotelydex || die "Failed to enable and start remotelydex user service"
    if command -v loginctl >/dev/null 2>&1; then
        loginctl enable-linger "${{USER:-$(id -un)}}" >/dev/null 2>&1 || echo "Note: run 'loginctl enable-linger $USER' if you want RemotelyDEX to keep running after logout."
    fi
fi

say "Initializing database / one-time setup code (if first run)"
RDX_DATA="$DATA" "$PY_BIN" "$APP/server/app.py" --version >/dev/null || die "server binary check failed"
USER_COUNT=0
if [ -f "$DATA/remotelydex.db" ]; then
    USER_COUNT="$(RDX_DATA="$DATA" "$PY_BIN" -c "import sqlite3; c=sqlite3.connect('$DATA/remotelydex.db'); print(c.execute('SELECT COUNT(*) FROM users').fetchone()[0])" 2>/dev/null || echo 0)"
fi
if [ "$USER_COUNT" = "0" ]; then
    CODE="$(RDX_DATA="$DATA" "$PY_BIN" "$APP/server/app.py" --show-setup-secret)" || die "Failed to initialize database or retrieve one-time setup code"
    [ -n "$CODE" ] || die "One-time setup code was empty"
    echo "One-time setup code: $CODE"
fi

say "Installation complete ($APP)"
exit 0

__PAYLOAD__
'''

OUT.write_text(preamble + b64 + "\n")
OUT.chmod(0o755)
print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")
