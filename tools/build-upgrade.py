#!/usr/bin/env python3
"""Build fail-closed, SHA-256 verified transactional upgrade package for RemotelyDEX v1.0.3."""
import base64
import hashlib
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
DIST = ROOT / "dist"
DIST.mkdir(parents=True, exist_ok=True)
OUT = DIST / "remotelydex-upgrade.sh"

FILES = ["requirements.txt"]
for sub in ("server", "relay", "web"):
    for p in sorted((SRC / sub).rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            FILES.append(str(p.relative_to(SRC)))

hashes = [hashlib.sha256((SRC / f).read_bytes()).hexdigest() for f in FILES]

payload = subprocess.run(
    ["tar", "czf", "-"] + FILES,
    cwd=SRC,
    capture_output=True,
    check=True,
).stdout
archive_hash = hashlib.sha256(payload).hexdigest()
b64 = base64.b64encode(payload).decode()


def q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


file_list = " ".join(q(f) for f in FILES)
hash_list = " ".join(q(h) for h in hashes)

script = f'''#!/usr/bin/env bash
# RemotelyDEX v1.0.3 — Transactional In-Place Upgrade (fail-closed + rollback)
# Preserves database, accounts, passwords, settings, and setup secrets.
# Env overrides:
#   RDX_APP        (default ~/.local/share/remotelydex/app)
#   RDX_PORT       (default 8770)
#   RDX_NO_RESTART (set to 1 to skip systemd restart/health-check)
set -u

APP="${{RDX_APP:-$HOME/.local/share/remotelydex/app}}"
PORT="${{RDX_PORT:-8770}}"
NO_RESTART="${{RDX_NO_RESTART:-0}}"
NO_SYS="${{RDX_NO_SYSTEMD:-0}}"
HEALTH_RETRIES="${{RDX_HEALTH_RETRIES:-20}}"
ARCHIVE_WANT="{archive_hash}"
FILES=({file_list})
HASHES=({hash_list})

say() {{ printf '\\n== %s\\n' "$*"; }}
die() {{ echo "FAILED: $*" >&2; exit 1; }}

[ -d "$APP/server" ] && [ -d "$APP/web" ] || die "application directory not found at $APP"
command -v python3 >/dev/null 2>&1 || die "python3 is required"

# Preflight BEFORE modifying anything: this release needs Python >= 3.10.
PY_VER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo unknown)"
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || die "Python 3.10 or newer is required (found $PY_VER). Upgrade aborted before modifying anything."
if [ -x "$APP/venv/bin/python3" ]; then
    "$APP/venv/bin/python3" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || die "the existing virtualenv at $APP/venv uses Python < 3.10, which cannot run this release's pinned dependencies - reinstall fresh (your data in ~/.local/share/remotelydex/data is preserved by the installer). Upgrade aborted; nothing was changed."
fi

STAGE="$(mktemp -d "${{TMPDIR:-/tmp}}/rdx-upgrade-XXXXXX")" || die "cannot create staging dir"
trap 'rm -rf "$STAGE"' EXIT

say "Validating embedded archive SHA-256"
ARCHIVE_GOT="$(sed -n '/^__PAYLOAD__$/,$p' "$0" | tail -n +2 | base64 -d | sha256sum | cut -d' ' -f1)"
[ "$ARCHIVE_GOT" = "$ARCHIVE_WANT" ] || die "archive hash mismatch"

say "Extracting to staging"
sed -n '/^__PAYLOAD__$/,$p' "$0" | tail -n +2 | base64 -d | gunzip -c | tar x -C "$STAGE" || die "extract failed"

say "Verifying every manifest file (fail closed)"
n=${{#FILES[@]}}
i=0
while [ "$i" -lt "$n" ]; do
    f="${{FILES[$i]}}"; want="${{HASHES[$i]}}"
    [ -f "$STAGE/$f" ] || die "missing staged file: $f"
    got="$(sha256sum "$STAGE/$f" | cut -d' ' -f1)"
    [ "$got" = "$want" ] || die "manifest mismatch for $f"
    i=$((i+1))
done

say "Validating staged application"
python3 -m py_compile "$STAGE/server/app.py" "$STAGE/server/main.py" "$STAGE/relay/relay_server.py" || die "staged python syntax error"
grep -q "viewport-fit=cover" "$STAGE/web/index.html" || die "missing viewport-fit=cover"
grep -q 'viewBox="0 0 64 64"' "$STAGE/web/assets/brand/brand-light.svg" || die "invalid brand-light.svg"

NEEDED=0
for f in "${{FILES[@]}}"; do
    if [ ! -f "$APP/$f" ]; then NEEDED=1; break; fi
    a="$(sha256sum "$APP/$f" | cut -d' ' -f1)"
    b="$(sha256sum "$STAGE/$f" | cut -d' ' -f1)"
    if [ "$a" != "$b" ]; then NEEDED=1; break; fi
done
if [ "$NEEDED" = "0" ]; then
    say "Already up to date (idempotent no-op)"
    exit 0
fi

SERVICE_WAS_ACTIVE=0
if [ "$NO_RESTART" != "1" ] && [ "$NO_SYS" != "1" ] && command -v systemctl >/dev/null 2>&1 && systemctl --user is-active --quiet remotelydex 2>/dev/null; then
    SERVICE_WAS_ACTIVE=1
    say "Stopping remotelydex service before upgrade"
    timeout 15 systemctl --user stop remotelydex || true
fi

TS="$(date +%Y%m%d-%H%M%S)"
BACKUP="$HOME/.local/share/remotelydex/backups/upgrade-$TS"
say "Backing up current app to $BACKUP/old"
mkdir -p "$BACKUP/old"
cp -a "$APP/." "$BACKUP/old/" || die "backup failed"
DATA_DIR_CUR="${{RDX_DATA:-$HOME/.local/share/remotelydex/data}}"
if [ -f "$DATA_DIR_CUR/remotelydex.db" ]; then
    mkdir -p "$BACKUP/data"
    python3 -c "import sqlite3; src=sqlite3.connect('$DATA_DIR_CUR/remotelydex.db'); dst=sqlite3.connect('$BACKUP/data/remotelydex.db'); src.backup(dst); dst.close(); src.close()" || die "database backup failed"
    chmod 600 "$BACKUP/data/remotelydex.db"
fi

do_rollback() {{
    if [ "$NO_SYS" != "1" ] && command -v systemctl >/dev/null 2>&1; then
        timeout 15 systemctl --user stop remotelydex 2>/dev/null || true
    fi
    rm -rf "$APP/server" "$APP/relay" "$APP/web"
    cp -a "$BACKUP/old/." "$APP/"
    if [ -f "$BACKUP/data/remotelydex.db" ]; then
        rm -f "$DATA_DIR_CUR/remotelydex.db-wal" "$DATA_DIR_CUR/remotelydex.db-shm"
        cp -f "$BACKUP/data/remotelydex.db" "$DATA_DIR_CUR/remotelydex.db" || die "database rollback restore failed"
        chmod 600 "$DATA_DIR_CUR/remotelydex.db" || die "database rollback chmod failed"
        python3 -c "import sqlite3,sys; c=sqlite3.connect('$DATA_DIR_CUR/remotelydex.db'); r=c.execute('PRAGMA integrity_check').fetchone()[0]; sys.exit(0 if r=='ok' else 1)" || die "database rollback integrity check failed"
    fi
    if [ "$NO_RESTART" != "1" ] && [ "$SERVICE_WAS_ACTIVE" = "1" ] && [ "$NO_SYS" != "1" ] && command -v systemctl >/dev/null 2>&1; then
        timeout 15 systemctl --user start remotelydex || true
    fi
}}

say "Activating new files ($n files)"
ROLLBACK=0
for f in "${{FILES[@]}}"; do
    mkdir -p "$APP/$(dirname "$f")"
    cp "$STAGE/$f" "$APP/$f" || {{ ROLLBACK=1; break; }}
done

if [ "$ROLLBACK" = "1" ]; then
    say "Copy failed — rolling back"
    do_rollback
    die "upgrade rolled back"
fi

if [ "${{RDX_OFFLINE_TEST:-0}}" != "1" ] && [ -x "$APP/venv/bin/python3" ] && [ -f "$APP/requirements.txt" ]; then
    "$APP/venv/bin/python3" -m pip install -q --no-input -r "$APP/requirements.txt" || {{
        say "Dependency update failed — rolling back"
        do_rollback
        die "upgrade rolled back"
    }}
fi

if [ "$NO_RESTART" = "1" ]; then
    say "Upgrade complete (RDX_NO_RESTART=1)"
    exit 0
fi

if [ "$NO_SYS" != "1" ] && command -v systemctl >/dev/null 2>&1; then
    if [ "$SERVICE_WAS_ACTIVE" = "1" ] || systemctl --user is-enabled --quiet remotelydex 2>/dev/null; then
        timeout 15 systemctl --user start remotelydex || ROLLBACK=1
    fi
fi

OK=0
if [ "$ROLLBACK" = "0" ]; then
    for _ in $(seq 1 "$HEALTH_RETRIES"); do
        if python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:$PORT/api/state', timeout=0.5)" >/dev/null 2>&1; then
            OK=1; break
        fi
        sleep 0.3
    done
fi

if [ "$OK" = "1" ]; then
    say "Upgrade complete and healthy. Backup kept at: $BACKUP"
    exit 0
fi

say "Health check failed — rolling back"
do_rollback
die "upgrade rolled back to previous version"

__PAYLOAD__
'''

OUT.write_text(script + b64 + "\n")
OUT.chmod(0o755)
print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")
