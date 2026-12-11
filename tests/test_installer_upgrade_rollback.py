#!/usr/bin/env python3
"""Test fresh installer, in-place upgrade, idempotency, DB preservation, and rollback."""
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "dist" / "install-remotelydex.sh"
UPGRADER = ROOT / "dist" / "remotelydex-upgrade.sh"


def run_installer_upgrade_rollback_checks():
    PASS = FAIL = 0

    def check(name, cond, extra=""):
        nonlocal PASS, FAIL
        if cond:
            PASS += 1
            print(f"  PASS  {name}")
        else:
            FAIL += 1
            print(f"  FAIL  {name}  {extra}")

    sandbox = pathlib.Path(tempfile.mkdtemp(prefix="rdx-inst-test-"))
    app_dir = sandbox / "app"
    data_dir = sandbox / "data"
    base_env = {k: v for k, v in os.environ.items() if k not in ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR")}
    # The installer needs the app's runtime deps to initialise the database.
    # Reuse the interpreter running this test (which has the test requirements)
    # instead of the bare system python3, so the harness tests rollback rather
    # than failing on missing fastapi/cryptography.
    pybin = sandbox / "bin"
    pybin.mkdir()
    (pybin / "python3").write_text(f"#!/bin/sh\nexec {sys.executable} \"$@\"\n")
    (pybin / "python3").chmod(0o755)
    env = dict(
        base_env,
        HOME=str(sandbox),
        PATH=f"{pybin}:{base_env.get('PATH', '')}",
        RDX_APP=str(app_dir),
        RDX_DATA=str(data_dir),
        RDX_NO_SYSTEMD="1",
        RDX_NO_RESTART="1",
        RDX_NO_VENV="1",
        RDX_HEALTH_RETRIES="2",
        RDX_OFFLINE_TEST="1",
    )

    try:
        print("== 1. Fresh install ==")
        r = subprocess.run(["bash", str(INSTALLER)], env=env, capture_output=True, text=True, timeout=60)
        check("fresh installer exits 0", r.returncode == 0, r.stderr)
        check("app server installed", (app_dir / "server" / "app.py").exists())
        check("app relay installed", (app_dir / "relay" / "relay_server.py").exists())
        check("setup-secret created", (data_dir / "setup-secret").exists())
        check("brand SVG installed", (app_dir / "web" / "assets" / "brand" / "brand-dark.svg").exists())

        # Insert a user record to verify upgrade preserves DB/accounts
        db = sqlite3.connect(data_dir / "remotelydex.db")
        db.execute("INSERT INTO users(username, display, pw, created) VALUES('alice', 'Alice', 's2$dummy', 12345)")
        db.commit()
        db.close()

        print("== 2. In-place upgrade (idempotent & DB-preserving) ==")
        r2 = subprocess.run(["bash", str(UPGRADER)], env=env, capture_output=True, text=True, timeout=60)
        check("upgrade exits 0 (idempotent)", r2.returncode == 0 and "idempotent" in r2.stdout.lower(), r2.stdout + r2.stderr)

        # Modify an app file, run upgrade, verify it restores & backs up while preserving DB
        (app_dir / "web" / "index.html").write_text("<!-- modified -->\n")
        r3 = subprocess.run(["bash", str(UPGRADER)], env=env, capture_output=True, text=True, timeout=60)
        check("upgrade updates modified app file", r3.returncode == 0 and "viewport-fit=cover" in (app_dir / "web" / "index.html").read_text())
        check("backup created", any((sandbox / ".local/share/remotelydex/backups").glob("upgrade-*")))

        db2 = sqlite3.connect(data_dir / "remotelydex.db")
        cnt = db2.execute("SELECT COUNT(*) FROM users WHERE username='alice'").fetchone()[0]
        db2.close()
        check("database & user account preserved across upgrade", cnt == 1)

        print("== 3. Rollback on failed health check ==")
        (app_dir / "web" / "index.html").write_text("<!-- sentinel-before-rollback -->\n")
        env_fail = dict(env, RDX_NO_RESTART="0", RDX_PORT="59999")
        r4 = subprocess.run(["bash", str(UPGRADER)], env=env_fail, capture_output=True, text=True, timeout=60)
        check("upgrade fails closed when health check fails", r4.returncode != 0)
        check("previous file restored by rollback", "sentinel-before-rollback" in (app_dir / "web" / "index.html").read_text())

    finally:
        shutil.rmtree(sandbox, ignore_errors=True)

    print(f"\n{PASS} passed, {FAIL} failed")
    return FAIL == 0


def test_installer_upgrade_rollback():
    assert run_installer_upgrade_rollback_checks()


if __name__ == "__main__":
    sys.exit(0 if run_installer_upgrade_rollback_checks() else 1)
