#!/usr/bin/env python3
"""Test fresh installer, in-place upgrade, idempotency, DB preservation, and rollback."""
import hashlib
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
    env = dict(
        base_env,
        HOME=str(sandbox),
        RDX_APP=str(app_dir),
        RDX_DATA=str(data_dir),
        RDX_NO_SYSTEMD="1",
        RDX_NO_RESTART="1",
        RDX_NO_VENV="1",
        RDX_HEALTH_RETRIES="2",
    )

    try:
        print("== 0. Python >=3.10 preflight (no partial install) ==")
        shim_dir = sandbox / "oldpython-bin"
        shim_dir.mkdir()
        real_py = shutil.which("python3") or "/usr/bin/python3"
        shim = shim_dir / "python3"
        shim.write_text("#!/bin/sh\ncase \"$*\" in *version_info*) exit 1;; esac\nexec \"%s\" \"$@\"\n" % real_py)
        shim.chmod(0o755)
        env_old = dict(env, PATH=str(shim_dir) + os.pathsep + env.get("PATH", ""))
        r0 = subprocess.run(["bash", str(INSTALLER)], env=env_old, capture_output=True, text=True, timeout=20)
        check("installer rejects Python <3.10", r0.returncode != 0, r0.stderr)
        check("preflight error names Python 3.10", "3.10" in (r0.stdout + r0.stderr), r0.stdout + r0.stderr)
        check("no partial install after preflight failure", not app_dir.exists() and not data_dir.exists())

        print("== 1. Fresh install ==")
        r = subprocess.run(["bash", str(INSTALLER)], env=env, capture_output=True, text=True, timeout=20)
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

        print("== 1b. Upgrader Python preflight leaves app untouched ==")
        main_before = hashlib.sha256((app_dir / "server" / "main.py").read_bytes()).hexdigest()
        r0u = subprocess.run(["bash", str(UPGRADER)], env=env_old, capture_output=True, text=True, timeout=20)
        check("upgrader rejects Python <3.10", r0u.returncode != 0 and "3.10" in (r0u.stdout + r0u.stderr), r0u.stdout + r0u.stderr)
        check("app untouched after upgrader preflight failure", hashlib.sha256((app_dir / "server" / "main.py").read_bytes()).hexdigest() == main_before)

        print("== 2. In-place upgrade (idempotent & DB-preserving) ==")
        r2 = subprocess.run(["bash", str(UPGRADER)], env=env, capture_output=True, text=True, timeout=20)
        check("upgrade exits 0 (idempotent)", r2.returncode == 0 and "idempotent" in r2.stdout.lower(), r2.stdout + r2.stderr)

        # Modify an app file, run upgrade, verify it restores & backs up while preserving DB
        (app_dir / "web" / "index.html").write_text("<!-- modified -->\n")
        r3 = subprocess.run(["bash", str(UPGRADER)], env=env, capture_output=True, text=True, timeout=20)
        check("upgrade updates modified app file", r3.returncode == 0 and "viewport-fit=cover" in (app_dir / "web" / "index.html").read_text())
        check("backup created", any((sandbox / ".local/share/remotelydex/backups").glob("upgrade-*")))

        db2 = sqlite3.connect(data_dir / "remotelydex.db")
        cnt = db2.execute("SELECT COUNT(*) FROM users WHERE username='alice'").fetchone()[0]
        db2.close()
        check("database & user account preserved across upgrade", cnt == 1)

        print("== 3. Rollback on failed health check ==")
        (app_dir / "web" / "index.html").write_text("<!-- sentinel-before-rollback -->\n")
        env_fail = dict(env, RDX_NO_RESTART="0", RDX_PORT="59999")
        r4 = subprocess.run(["bash", str(UPGRADER)], env=env_fail, capture_output=True, text=True, timeout=20)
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
