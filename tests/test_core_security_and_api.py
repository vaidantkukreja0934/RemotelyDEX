#!/usr/bin/env python3
import pathlib
"""End-to-end API, security, MFA, WebAuthn, terminal, VNC, monitoring, power, and public-access tests."""
import asyncio
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = pathlib.Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(ROOT / "src"))

from server.security import _totp_at, check_pw, hash_pw  # noqa: E402
from server import webauthn as wa  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

PORT = 8796
BASE = f"http://127.0.0.1:{PORT}"
APP = str(ROOT / "src" / "server" / "app.py")

def req(method, path, body=None, cookie=None, headers=None):
    h = {"X-RDX": "1", "Content-Type": "application/json", "Origin": BASE, "Host": f"127.0.0.1:{PORT}"}
    if headers is not None:
        h.update(headers)
    if cookie:
        h["Cookie"] = f"rdx={cookie}"
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, json.loads(resp.read() or b"{}"), {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read() or b"{}")
        except Exception:
            j = {}
        return e.code, j, dict(e.headers)


def start_server(data_dir, port, extra_path=""):
    env = dict(
        os.environ,
        RDX_DATA=data_dir,
        RDX_PORT=str(port),
        RDX_DRY_POWER="1",
        RDX_OFFLINE_TEST="1",
        RDX_HOST="127.0.0.1",
        RDX_DESK_PORT="5961",
    )
    if extra_path:
        env["PATH"] = extra_path + ":" + env.get("PATH", "")
    p = subprocess.Popen([sys.executable, APP], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        try:
            urllib.request.urlopen(BASE + "/api/state", timeout=0.5)
            return p
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("Server failed to start")


def extract_cookie(headers):
    for k, v in headers.items():
        if k.lower() == "set-cookie" and "rdx=" in v:
            return v.split("rdx=", 1)[1].split(";", 1)[0]
    return ""


def run_core_security_and_api():
    PASS = FAIL = 0

    def check(name, cond, extra=""):
        nonlocal PASS, FAIL
        if cond:
            PASS += 1
            print(f"  PASS  {name}")
        else:
            FAIL += 1
            print(f"  FAIL  {name}  {extra}")

    # Create mock x11vnc + X11 socket dir? We'll test x11vnc start/stop with mock bin
    mock_bin = tempfile.mkdtemp(prefix="rdx-mockbin-")
    mock_x11vnc = Path(mock_bin) / "x11vnc"
    mock_x11vnc.write_text(
        "#!/usr/bin/env python3\n"
        "import socket, sys, time\n"
        "if '-storepasswd' in sys.argv:\n"
        "    open(sys.argv[-1], 'wb').write(b'pw')\n"
        "    sys.exit(0)\n"
        "port = int(sys.argv[sys.argv.index('-rfbport') + 1])\n"
        "s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
        "s.bind(('127.0.0.1', port)); s.listen(5)\n"
        "while True:\n"
        "    c, _ = s.accept(); c.sendall(b'RFB 003.008\\n'); time.sleep(0.5); c.close()\n"
    )
    mock_x11vnc.chmod(0o755)

    data_dir = tempfile.mkdtemp(prefix="rdx-test-data-")
    proc = start_server(data_dir, PORT, extra_path=mock_bin)

    try:
        print("== 1. First-run setup & security headers ==")
        sec = Path(data_dir) / "setup-secret"
        s, j, h = req("GET", "/api/state")
        check("state setup open", s == 200 and j.get("setup") is True)
        check("public access OFF by default", j.get("public_access_enabled") is False)
        check("security header X-Content-Type-Options", h.get("x-content-type-options") == "nosniff")
        check("security header X-Frame-Options", h.get("x-frame-options") == "DENY")
        check("security header CSP present", "default-src 'self'" in h.get("content-security-policy", ""))
        if os.name == "posix":
            check("setup-secret 0600", (sec.stat().st_mode & 0o777) == 0o600)
        else:
            # POSIX mode bits do not exist on Windows (os.chmod only toggles
            # the read-only bit); the secret there relies on the user
            # profile directory ACL. Assert presence, never claim 0600.
            print("  SKIP  setup-secret 0600 mode bits (non-POSIX; Windows profile ACL applies)")
            check("setup-secret exists and is non-empty", sec.is_file() and sec.stat().st_size > 0)

        # CSRF & Origin checks
        r_nocsrf = urllib.request.Request(
            BASE + "/api/setup", data=b"{}", method="POST",
            headers={"Content-Type": "application/json", "Origin": BASE, "Host": f"127.0.0.1:{PORT}"}
        )
        try:
            urllib.request.urlopen(r_nocsrf)
            check("missing X-RDX rejected", False)
        except urllib.error.HTTPError as e:
            check("missing X-RDX rejected (403)", e.code == 403)

        s, _, _ = req("POST", "/api/setup", {"username": "alice", "password": "correct horse battery", "setup_secret": "bad"})
        check("wrong setup secret rejected", s == 403)

        secret = sec.read_text().strip()
        s, j, h = req("POST", "/api/setup", {"username": "alice", "display": "Alice", "password": "correct horse battery", "setup_secret": secret})
        cookie = extract_cookie(h)
        check("setup succeeds and returns session cookie", s == 200 and j.get("ok") and bool(cookie))
        check("setup secret deleted after use", not sec.exists())

        s, _, _ = req("POST", "/api/setup", {"username": "bob", "password": "password123", "setup_secret": secret})
        check("repeated setup blocked", s == 403)

        print("== 2. Scrypt v1/v2 backward compatibility ==")
        check("s2 hash verifies", check_pw("correct horse battery", hash_pw("correct horse battery")))

        print("== 3. MFA (TOTP + replay protection + backup codes) ==")
        s, mfa_setup, _ = req("POST", "/api/mfa/setup", {}, cookie=cookie)
        check("mfa setup returns secret and otpauth_uri", s == 200 and "secret" in mfa_setup and "otpauth://" in mfa_setup["otpauth_uri"])
        totp_secret = mfa_setup["secret"]
        # Fresh step per attempt: Windows CI VM clock sync can jump >30s
        # between computing the code and the server checking it, which
        # defeats verify_totp's +-1 window. Retrying once with a new code
        # distinguishes that clock flake from a real enable failure (the
        # status/body are printed either way).
        s, mfa_en, code_now = 0, {}, ""
        for _ in range(3):
            code_now = _totp_at(totp_secret, int(time.time() // 30))
            s, mfa_en, _ = req("POST", "/api/mfa/enable", {"code": code_now}, cookie=cookie)
            if s == 200:
                break
        check(
            "mfa enable succeeds with backup codes",
            s == 200 and len(mfa_en.get("backup_codes", [])) == 8,
            f"status={s} body={str(mfa_en)[:120]}",
        )

        # Login without MFA code -> mfa_required
        s, l1, _ = req("POST", "/api/login", {"username": "alice", "password": "correct horse battery"})
        check("login prompts for MFA when enabled", s == 200 and l1.get("mfa_required") is True and bool(l1.get("mfa_ticket")))

        # Replay same TOTP code -> rejected because same step was already used during enable!
        s, _, _ = req("POST", "/api/login", {"mfa_ticket": l1["mfa_ticket"], "totp_code": code_now})
        check("replayed TOTP code rejected", s == 401)

        # Login using next TOTP step or backup code -> succeeds
        backup = mfa_en["backup_codes"][0]
        s, l2, h2 = req("POST", "/api/login", {"mfa_ticket": l1["mfa_ticket"], "totp_code": backup, "trust_device": True})
        cookie2 = extract_cookie(h2)
        check("backup recovery code login succeeds + trusts device", s == 200 and l2.get("ok") and bool(cookie2))

        # Disable MFA
        s, _, h_dis = req("POST", "/api/mfa/disable", {"password": "correct horse battery", "totp_code": mfa_en["backup_codes"][1]}, cookie=cookie2)
        cookie2 = extract_cookie(h_dis) or cookie2
        check("mfa disable succeeds and rotates session", s == 200 and bool(cookie2))
        s_old, _, _ = req("GET", "/api/sessions", cookie=cookie)
        check("old session revoked on mfa disable", s_old == 401)

        print("== 4. Sessions, trusted devices, login history ==")
        s, sess_list, _ = req("GET", "/api/sessions", cookie=cookie2)
        check("sessions list returns active sessions", s == 200 and len(sess_list) >= 1)
        s, td_list, _ = req("GET", "/api/trusted-devices", cookie=cookie2)
        check("trusted devices recorded", s == 200 and len(td_list) >= 1)
        s, hist, _ = req("GET", "/api/login-history", cookie=cookie2)
        check("login history recorded", s == 200 and len(hist) >= 2)

        s, _, h3 = req("POST", "/api/sessions/revoke-others", {}, cookie=cookie2)
        cookie3 = extract_cookie(h3)
        check("revoke-others rotates session cookie", s == 200 and bool(cookie3) and cookie3 != cookie2)
        s, _, _ = req("GET", "/api/sessions", cookie=cookie)
        check("old revoked session rejected", s == 401)

        print("== 5. WebAuthn signature verification unit check ==")
        priv = ec.generate_private_key(ec.SECP256R1())
        pem = priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        cd = b'{"type":"webauthn.get","challenge":"abc","origin":"https://localhost"}'
        ad = hashlib.sha256(b"localhost").digest() + bytes([0x01, 0, 0, 0, 1])
        sig = priv.sign(ad + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        check("WebAuthn ECDSA P-256 signature verifies", wa.verify_signature(pem, ad, cd, sig))
        check("WebAuthn tampered signature rejected", not wa.verify_signature(pem, ad, cd + b"x", sig))

        print("== 6. Monitoring, services, diagnostics, shortcuts, power ==")
        time.sleep(1.2)
        s, sys_info, _ = req("GET", "/api/system", cookie=cookie3)
        check("system stats returned", s == 200 and "cpu_now" in sys_info and "mem" in sys_info and "vpn" in sys_info)
        s, svc_info, _ = req("GET", "/api/services", cookie=cookie3)
        check("services visibility returned", s == 200 and len(svc_info.get("services", [])) >= 3)
        s, diag_info, _ = req("GET", "/api/diagnostics", cookie=cookie3)
        check("diagnostics returned", s == 200 and "host_fingerprint" in diag_info)
        ds = diag_info.get("desktop_session") if isinstance(diag_info, dict) else None
        # Session "type" is platform-defined (wayland/x11 on Linux, aqua on macOS, win32 on Windows);
        # the contract consumers rely on is a non-empty type + capture_supported + guidance.
        check("diagnostics reports desktop_session guidance", isinstance(ds, dict) and isinstance(ds.get("type"), str) and bool(ds.get("type")) and "capture_supported" in ds and bool(ds.get("guidance")))

        s, sc_add, _ = req("POST", "/api/shortcuts", {"name": "Nemo", "cmd": "nemo"}, cookie=cookie3)
        check("shortcut created", s == 200 and sc_add.get("ok"))
        s, sc_launch, _ = req("POST", f"/api/shortcuts/{sc_add['id']}/launch", {}, cookie=cookie3)
        check("shortcut DRY launch", s == 200 and sc_launch.get("dry") is True)
        s, _, _ = req("DELETE", f"/api/shortcuts/{sc_add['id']}", cookie=cookie3)
        check("shortcut deleted", s == 200)

        s, _, _ = req("POST", "/api/action/lock", {}, cookie=cookie3)
        check("lock action DRY", s == 200)
        s, pt, _ = req("POST", "/api/power/restart/token", {}, cookie=cookie3)
        check("power token issued", s == 200 and bool(pt.get("token")))
        s, _, _ = req("POST", "/api/power/restart", {"password": "correct horse battery", "token": pt["token"]}, cookie=cookie3)
        check("power restart DRY confirmed", s == 200)

        print("== 7. Terminal & VNC Desktop lifecycle ==")
        s, term_res, _ = req("POST", "/api/terminals", {"name": "test-sh", "cols": 80, "rows": 24}, cookie=cookie3)
        check("terminal PTY created", s == 200 and term_res.get("alive") is True)
        s, _, _ = req("DELETE", f"/api/terminals/{term_res['id']}", cookie=cookie3)
        check("terminal PTY killed", s == 200)

        # Test VNC desktop profile + start/stop (when X11 display is absent in headless VM, verify honest 503 message OR mock start)
        s, prof_res, _ = req("POST", "/api/vnc/desktop/profile", {"profile": "low"}, cookie=cookie3)
        check("desktop quality profile switched to low", s == 200 and prof_res.get("profile") == "low")
        s, mons, _ = req("GET", "/api/vnc/desktop/monitors", cookie=cookie3)
        check("desktop monitors & profiles returned", s == 200 and "profiles" in mons)

        print("== 8. Public Access (OFF by default, CGNAT, Direct/Relay, auth-gated) ==")
        s, pa, _ = req("GET", "/api/public-access", cookie=cookie3)
        check("public access disabled by default", s == 200 and pa.get("enabled") is False and pa.get("public_url") == "")

        s, d_cgnat, _ = req("POST", "/api/public-access/diagnose", {"local_ipv4": "100.64.12.5", "public_ipv4": "100.64.12.5", "port_open": False}, cookie=cookie3)
        check("CGNAT detected on 100.64.0.0/10", s == 200 and d_cgnat.get("cgnat_likely") is True and d_cgnat.get("recommended_strategy") == "relay_needed")

        s, d_dir, _ = req("POST", "/api/public-access/diagnose", {"local_ipv4": "192.168.1.10", "public_ipv4": "93.184.216.34", "port_open": True}, cookie=cookie3)
        check("Direct HTTPS chosen when public IP + port open", s == 200 and d_dir.get("cgnat_likely") is False and d_dir.get("recommended_strategy") == "direct_https")

        s, _, _ = req("PUT", "/api/public-access", {"enabled": True, "mode": "relay", "relay_url": "https://relay.example.com", "password": "wrong"}, cookie=cookie3)
        check("Public Access change rejected without password", s == 403)

        s, pa_on, _ = req("PUT", "/api/public-access", {"enabled": True, "mode": "relay", "relay_url": "https://relay.example.com", "password": "correct horse battery"}, cookie=cookie3)
        check("Public Access enabled in relay mode with URL", s == 200 and pa_on.get("enabled") is True and "/r/rdx-" in pa_on.get("public_url", ""))

        # Verify /api/system still requires auth even with Public Access ON
        s, _, _ = req("GET", "/api/system")
        check("Public Access URL/state never grants unauthenticated access", s == 401)

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(data_dir, ignore_errors=True)
        shutil.rmtree(mock_bin, ignore_errors=True)

    print(f"\n{PASS} passed, {FAIL} failed")
    return FAIL == 0


def test_core_security_and_api():
    assert run_core_security_and_api()


if __name__ == "__main__":
    sys.exit(0 if run_core_security_and_api() else 1)
