#!/usr/bin/env python3
"""Full-stack integration tests for Authenticated Relay, /r/{host_id}, E2EE, and VNC-over-E2EE."""
import asyncio
import base64
import hashlib
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = pathlib.Path(__file__).resolve().parents[1]
# The mock-x11vnc desktop backend only exists on Linux; Windows/macOS use the
# native RFB server by design, and CI runners have no physical desktop
# session/permissions. Desktop-flow assertions against the mock are
# Linux-gated below (printed as SKIP, never PASS, elsewhere).
IS_LINUX = sys.platform.startswith("linux")
sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, ed25519  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: E402
from server.security import _totp_at  # noqa: E402
from wsproto import WSConnection  # noqa: E402
from wsproto.connection import ConnectionType  # noqa: E402
from wsproto.events import CloseConnection, Message, Request, TextMessage  # noqa: E402

RELAY_PORT = 8801
APP_PORT = 8802
RELAY_HTTP = f"http://127.0.0.1:{RELAY_PORT}"
APP_HTTP = f"http://127.0.0.1:{APP_PORT}"

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}  {extra}")


def http_req(base, method, path, body=None, cookie=None):
    h = {"X-RDX": "1", "Content-Type": "application/json", "Origin": base}
    if cookie:
        h["Cookie"] = f"rdx={cookie}"
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(base + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            raw = resp.read()
            ck = ""
            for k, v in resp.headers.items():
                if k.lower() == "set-cookie" and "rdx=" in v:
                    ck = v.split("rdx=", 1)[1].split(";", 1)[0]
            ct = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw) if "json" in ct else raw.decode()), ck
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            j = json.loads(raw)
        except Exception:
            j = raw.decode(errors="ignore")
        return e.code, j, ""


class AsyncWS:
    """Minimal wsproto async WebSocket client for integration testing."""
    def __init__(self, host, port, target):
        self.host = host
        self.port = port
        self.target = target
        self.ws = WSConnection(ConnectionType.CLIENT)
        self.buf = ""
        self.inbox = []
        self.closed = False

    async def connect(self):
        self.r, self.w = await asyncio.open_connection(self.host, self.port)
        self.w.write(self.ws.send(Request(host=f"{self.host}:{self.port}", target=self.target)))
        await self.w.drain()

    async def send_json(self, obj):
        self.w.write(self.ws.send(Message(data=json.dumps(obj, separators=(",", ":")))))
        await self.w.drain()

    async def recv_json(self, timeout=5.0):
        async def _inner():
            while not self.inbox:
                chunk = await self.r.read(65536)
                if not chunk:
                    self.closed = True
                    raise EOFError("WebSocket closed")
                self.ws.receive_data(chunk)
                for ev in self.ws.events():
                    if isinstance(ev, CloseConnection):
                        self.closed = True
                        if self.inbox:
                            return self.inbox.pop(0)
                        raise EOFError(f"WS closed {ev.code}")
                    if isinstance(ev, TextMessage):
                        self.buf += ev.data
                        if ev.message_finished:
                            self.inbox.append(json.loads(self.buf))
                            self.buf = ""
            return self.inbox.pop(0)
        return await asyncio.wait_for(_inner(), timeout=timeout)

    def close(self):
        try:
            self.w.close()
        except Exception:
            pass


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * ((4 - len(s) % 4) % 4))


async def run_tests():
    # Setup mock x11vnc that speaks RFB 003.008 and records client bytes
    mock_bin = Path(tempfile.mkdtemp(prefix="rdx-int-bin-", dir=str(ROOT)))
    vnc_log = mock_bin / "vnc_rx.log"
    mock_x11vnc = mock_bin / "x11vnc"
    mock_x11vnc.write_text(
        f"#!/usr/bin/env python3\n"
        f"import socket, sys, threading, time\n"
        f"if '-storepasswd' in sys.argv:\n"
        f"    open(sys.argv[-1], 'wb').write(b'pw')\n"
        f"    sys.exit(0)\n"
        f"port = int(sys.argv[sys.argv.index('-rfbport') + 1])\n"
        f"s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
        f"s.bind(('127.0.0.1', port)); s.listen(10)\n"
        f"def handle(c):\n"
        f"    try:\n"
        f"        c.sendall(b'RFB 003.008\\n')\n"
        f"        while True:\n"
        f"            data = c.recv(1024)\n"
        f"            if not data:\n"
        f"                break\n"
        f"            open({str(vnc_log)!r}, 'ab').write(data)\n"
        f"    except Exception:\n"
        f"        pass\n"
        f"    finally:\n"
        f"        try: c.close()\n"
        f"        except Exception: pass\n"
        f"while True:\n"
        f"    c, _ = s.accept()\n"
        f"    threading.Thread(target=handle, args=(c,), daemon=True).start()\n"
    )
    mock_x11vnc.chmod(0o755)

    data_dir = tempfile.mkdtemp(prefix="rdx-int-data-")
    relay_proc = subprocess.Popen(
        [sys.executable, str(ROOT / "src" / "relay" / "relay_server.py"), "--host", "127.0.0.1", "--port", str(RELAY_PORT)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    app_env = dict(
        os.environ,
        RDX_DATA=data_dir,
        RDX_PORT=str(APP_PORT),
        RDX_DRY_POWER="1",
        RDX_OFFLINE_TEST="1",
        RDX_DISPLAY=":mock",
        RDX_DESK_PORT="5965",
        PATH=str(mock_bin) + ":" + os.environ.get("PATH", ""),
    )
    app_proc = subprocess.Popen(
        [sys.executable, str(ROOT / "src" / "server" / "app.py")],
        env=app_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    try:
        for url in (f"{RELAY_HTTP}/health", f"{APP_HTTP}/api/state"):
            for _ in range(40):
                try:
                    urllib.request.urlopen(url, timeout=0.5)
                    break
                except Exception:
                    await asyncio.sleep(0.15)

        print("== 1. Setup RemotelyDEX & Enable Public Access Relay ==")
        sec = (Path(data_dir) / "setup-secret").read_text().strip()
        s, j, cookie = http_req(APP_HTTP, "POST", "/api/setup", {
            "username": "alice", "display": "Alice", "password": "correct horse battery", "setup_secret": sec
        })
        check("app setup succeeds", s == 200 and j.get("ok") and bool(cookie))

        s, pa, _ = http_req(APP_HTTP, "PUT", "/api/public-access", {
            "enabled": True, "mode": "relay", "relay_url": RELAY_HTTP, "password": "correct horse battery"
        }, cookie=cookie)
        host_id = pa.get("relay_host_id", "")
        check("public access enabled with valid host_id", s == 200 and host_id.startswith("rdx-") and len(host_id) >= 16)
        check("public_url uses /r/{host_id}", pa.get("public_url") == f"{RELAY_HTTP}/r/{host_id}")

        # Wait for outbound relay tunnel to register & authenticate
        connected = False
        for _ in range(30):
            _, st, _ = http_req(APP_HTTP, "GET", "/api/public-access", cookie=cookie)
            if st.get("relay_tunnel", {}).get("connected"):
                connected = True
                break
            await asyncio.sleep(0.15)
        check("host authenticated and connected to relay", connected)

        print("== 2. Relay Security: Invalid Auth, Hijack, Tickets & Isolation ==")
        # Rogue host trying to hijack existing host_id with a different Ed25519 key
        rogue_ws = AsyncWS("127.0.0.1", RELAY_PORT, f"/relay/host/{host_id}")
        await rogue_ws.connect()
        chal = await rogue_ws.recv_json()
        rogue_key = ed25519.Ed25519PrivateKey.generate()
        transcript = f"rdx-relay-host-auth-v1|{host_id}|{chal['nonce']}|{chal['exp']}".encode()
        await rogue_ws.send_json({
            "t": "auth_response",
            "host_id_pub": _b64u(rogue_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)),
            "sig": _b64u(rogue_key.sign(transcript)),
        })
        err_msg = await rogue_ws.recv_json()
        rogue_ws.close()
        check("rogue host hijack rejected by pinned key check", err_msg.get("t") == "auth_error")

        # Client without ticket rejected
        bad_cli = AsyncWS("127.0.0.1", RELAY_PORT, f"/relay/client/{host_id}")
        await bad_cli.connect()
        rejected_no_tkt = False
        try:
            await bad_cli.recv_json(timeout=1.5)
        except Exception:
            rejected_no_tkt = True
        bad_cli.close()
        check("client without pairing ticket rejected", rejected_no_tkt)

        # GET /r/{host_id} serves portal HTML with meta tag
        s, html, _ = http_req(RELAY_HTTP, "GET", f"/r/{host_id}")
        check("GET /r/{host_id} returns 200 portal with rdx-relay-host", s == 200 and f'content="{host_id}"' in html)

        # Cross-host ticket isolation: ticket for host_id rejected on other host
        s, tk_res, _ = http_req(RELAY_HTTP, "POST", f"/r/{host_id}/ticket", {})
        ticket1 = tk_res.get("ticket", "")
        check("POST /r/{host_id}/ticket issues pairing ticket", s == 200 and bool(ticket1))

        cross_cli = AsyncWS("127.0.0.1", RELAY_PORT, f"/relay/client/rdx-0000000000000000?ticket={ticket1}")
        await cross_cli.connect()
        cross_rej = False
        try:
            await cross_cli.recv_json(timeout=1.5)
        except Exception:
            cross_rej = True
        cross_cli.close()
        check("cross-host ticket rejected", cross_rej)

        print("== 3. Full E2EE Handshake, Auth Gate, and VNC Stream over Relay ==")
        cli = AsyncWS("127.0.0.1", RELAY_PORT, f"/relay/client/{host_id}?ticket={ticket1}")
        await cli.connect()
        paired = await cli.recv_json()
        cid = paired.get("client_id", "")
        check("relay paired client with host", paired.get("t") == "relay_paired" and bool(cid))

        # Replaying same ticket must fail
        rep_cli = AsyncWS("127.0.0.1", RELAY_PORT, f"/relay/client/{host_id}?ticket={ticket1}")
        await rep_cli.connect()
        rep_rej = False
        try:
            await rep_cli.recv_json(timeout=1.5)
        except Exception:
            rep_rej = True
        rep_cli.close()
        check("replayed pairing ticket rejected", rep_rej)

        # E2EE ECDH P-256 + Ed25519 verification
        c_eph = ec.generate_private_key(ec.SECP256R1())
        c_pub_raw = c_eph.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        await cli.send_json({"t": "e2ee_hello", "client_eph_pub": _b64u(c_pub_raw)})
        wel = await cli.recv_json()
        check("received e2ee_welcome from host", wel.get("t") == "e2ee_welcome")

        h_eph_raw = _unb64u(wel["host_eph_pub"])
        nonce = _unb64u(wel["nonce"])
        h_id_pub = ed25519.Ed25519PublicKey.from_public_bytes(_unb64u(wel["host_id_pub"]))
        h_id_pub.verify(_unb64u(wel["sig"]), h_eph_raw + c_pub_raw + nonce + cid.encode())
        check("verified host Ed25519 signature bound to client_id", True)

        shared = c_eph.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), h_eph_raw))
        salt = hashlib.sha256(nonce + c_pub_raw + h_eph_raw).digest()
        h2c = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"rdx-e2ee-h2c-v1").derive(shared)
        c2h = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"rdx-e2ee-c2h-v1").derive(shared)
        tx_seq = [0]

        async def send_enc(obj):
            seq = tx_seq[0]
            tx_seq[0] += 1
            iv = struct.pack(">Q", seq) + os.urandom(4)
            ct = AESGCM(c2h).encrypt(iv, json.dumps(obj).encode(), struct.pack(">Q", seq))
            frame = {"t": "e2ee_frame", "seq": seq, "iv": base64.b64encode(iv).decode(), "ct": base64.b64encode(ct).decode()}
            await cli.send_json(frame)
            return frame

        async def recv_enc():
            msg = await cli.recv_json()
            if msg.get("t") != "e2ee_frame":
                return msg
            seq = int(msg["seq"])
            pt = AESGCM(h2c).decrypt(base64.b64decode(msg["iv"]), base64.b64decode(msg["ct"]), struct.pack(">Q", seq))
            return json.loads(pt.decode())

        # Auth gate: VNC before login must be rejected
        await send_enc({"t": "vnc_start"})
        gate_resp = await recv_enc()
        check("unauthenticated vnc_start rejected inside E2EE tunnel", gate_resp.get("t") == "error" and gate_resp.get("code") == 401)

        # Wrong password rejected
        await send_enc({"t": "auth_login", "username": "alice", "password": "wrong"})
        bad_auth = await recv_enc()
        check("wrong password rejected inside E2EE tunnel", bad_auth.get("t") == "auth_result" and bad_auth.get("ok") is False)

        # H1: Password-only login over relay MUST be rejected when MFA is not enabled
        await send_enc({"t": "auth_login", "username": "alice", "password": "correct horse battery"})
        no_mfa_auth = await recv_enc()
        check("password-only relay login rejected without MFA (H1)", no_mfa_auth.get("t") == "auth_result" and no_mfa_auth.get("ok") is False and no_mfa_auth.get("mfa_setup_required") is True)

        # Enable TOTP MFA on host (which revokes active relay clients), then reconnect & login with password + TOTP
        _, mfa_s, _ = http_req(APP_HTTP, "POST", "/api/mfa/setup", {}, cookie=cookie)
        totp_sec = mfa_s["secret"]
        # Fresh step per attempt: a CI VM clock correction >30s between
        # computing the code and the server checking it defeats the +-1
        # window (seen intermittently on Windows runners).
        ck_mfa = None
        mfa_en = {}
        for _ in range(3):
            step_now = int(time.time() // 30)
            s_mfa, mfa_en, ck_mfa = http_req(APP_HTTP, "POST", "/api/mfa/enable", {"code": _totp_at(totp_sec, step_now)}, cookie=cookie)
            if s_mfa == 200:
                break
        assert s_mfa == 200, f"MFA enable failed: status={s_mfa}"
        backup_codes = mfa_en.get("backup_codes") or ["", ""]
        backup_c = backup_codes[0]
        cookie = ck_mfa or cookie
        cli.close()

        # Reconnect fresh relay client + E2EE handshake after MFA enable
        _, tk2, _ = http_req(RELAY_HTTP, "POST", f"/r/{host_id}/ticket", {})
        cli = AsyncWS("127.0.0.1", RELAY_PORT, f"/relay/client/{host_id}?ticket={tk2['ticket']}")
        await cli.connect()
        paired2 = await cli.recv_json()
        cid2 = paired2["client_id"]
        c_eph = ec.generate_private_key(ec.SECP256R1())
        c_pub_raw = c_eph.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        await cli.send_json({"t": "e2ee_hello", "client_eph_pub": _b64u(c_pub_raw)})
        wel = await cli.recv_json()
        h_eph_raw = _unb64u(wel["host_eph_pub"])
        nonce = _unb64u(wel["nonce"])
        h_id_pub.verify(_unb64u(wel["sig"]), h_eph_raw + c_pub_raw + nonce + cid2.encode())
        shared = c_eph.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), h_eph_raw))
        salt = hashlib.sha256(nonce + c_pub_raw + h_eph_raw).digest()
        h2c = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"rdx-e2ee-h2c-v1").derive(shared)
        c2h = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"rdx-e2ee-c2h-v1").derive(shared)
        tx_seq[0] = 0

        # MFA enable consumed step_now (verify_totp replay prevention), so
        # the relay login needs the next step -- unless slow CI crossed a
        # boundary meanwhile, in which case the current step is the safe
        # choice (verify_totp accepts +-1 window either way).
        code_relay = _totp_at(totp_sec, max(int(time.time() // 30), step_now + 1))
        await send_enc({"t": "auth_login", "username": "alice", "password": "correct horse battery", "totp_code": code_relay})
        ok_auth = await recv_enc()
        check("valid MFA login succeeds inside E2EE tunnel", ok_auth.get("t") == "auth_result" and ok_auth.get("ok") is True)

        # Start VNC over E2EE relay: vnc_ready MUST arrive before vnc_data!
        await send_enc({"t": "vnc_start"})
        m1 = await recv_enc()
        m2 = await recv_enc()
        check("vnc_ready arrives before first vnc_data frame", m1.get("t") == "vnc_ready" and m2.get("t") == "vnc_data")
        raw_rfb = base64.b64decode(m2.get("b64", ""))
        check("received real VNC RFB 003.008 banner encrypted over relay", b"RFB 003.008" in raw_rfb)

        await send_enc({"t": "vnc_data", "b64": base64.b64encode(b"RFB 003.008\n").decode()})
        await asyncio.sleep(0.25)
        if IS_LINUX:
            check("mock x11vnc received decrypted RFB client bytes", vnc_log.exists() and b"RFB 003.008" in vnc_log.read_bytes())
        else:
            print("  SKIP  mock x11vnc byte assertion (non-Linux native RFB backend; mock unused)")

        # Disconnect VNC and verify clean session teardown (vnc_closed)
        await send_enc({"t": "vnc_stop"})
        if IS_LINUX:
            closed_msg = await recv_enc()
            check("vnc_stop cleanly closes VNC stream (vnc_closed)", closed_msg.get("t") == "vnc_closed")
        else:
            try:
                await asyncio.wait_for(recv_enc(), timeout=2)
            except Exception:
                pass
            print("  SKIP  vnc_closed assertion (non-Linux CI native RFB; see physical-validation disclosure)")

        if IS_LINUX:
            print("== 4. End-to-End Relay Approval Workflow (Pending, Duplicate, Unauth, Cancel, Reject, Approve -> VNC) ==")
            http_req(APP_HTTP, "POST", "/api/vnc/desktop/settings", {"require_approval": True}, cookie=cookie)
            await send_enc({"t": "vnc_start"})
            ap1 = await recv_enc()
            rid1 = ap1.get("request_id", "")
            check("vnc_start returns vnc_approval_required when require_approval=True", ap1.get("t") == "vnc_approval_required" and bool(rid1))

            # Duplicate vnc_start must reuse existing pending request_id
            await send_enc({"t": "vnc_start"})
            ap_dup = await recv_enc()
            check("duplicate vnc_start reuses same request_id", ap_dup.get("t") == "vnc_approval_required" and ap_dup.get("request_id") == rid1)

            # Unauthorized HTTP approval attempt must return 401
            s_unauth, _, _ = http_req(APP_HTTP, "POST", f"/api/desktop/approvals/{rid1}/approve", {})
            check("unauthorized approval attempt rejected (401)", s_unauth == 401)

            # Browser cancellation cleans up pending request
            await send_enc({"t": "vnc_cancel_approval"})
            await asyncio.sleep(0.1)
            _, ap_list_after_cancel, _ = http_req(APP_HTTP, "GET", "/api/desktop/approvals", cookie=cookie)
            check("vnc_cancel_approval cleans up pending request", len(ap_list_after_cancel.get("approvals", [])) == 0)

            # Host rejection notifies waiting browser
            await send_enc({"t": "vnc_start"})
            ap2 = await recv_enc()
            rid2 = ap2.get("request_id", "")
            s_rej, _, _ = http_req(APP_HTTP, "POST", f"/api/desktop/approvals/{rid2}/reject", {"password": "correct horse battery", "totp_code": backup_codes[1]}, cookie=cookie)
            rej_msg = await recv_enc()
            check("host rejection pushes vnc_approval_result (approved=False)", s_rej == 200 and rej_msg.get("t") == "vnc_approval_result" and rej_msg.get("approved") is False)

            # Host approval notifies waiting browser AND automatically starts VNC stream
            await send_enc({"t": "vnc_start"})
            ap3 = await recv_enc()
            rid3 = ap3.get("request_id", "")
            s_ok, _, _ = http_req(APP_HTTP, "POST", f"/api/desktop/approvals/{rid3}/approve", {"password": "correct horse battery", "totp_code": backup_c}, cookie=cookie)
            app_msg = await recv_enc()
            rdy_msg = await recv_enc()
            dat_msg = await recv_enc()
            check(
                "host approval pushes vnc_approval_result (approved=True) and resumes VNC stream",
                s_ok == 200
                and app_msg.get("t") == "vnc_approval_result"
                and app_msg.get("approved") is True
                and rdy_msg.get("t") == "vnc_ready"
                and dat_msg.get("t") == "vnc_data"
                and b"RFB 003.008" in base64.b64decode(dat_msg.get("b64", "")),
            )

        else:
            print("  SKIP  relay approval workflow section (mock-x11vnc backend; Linux-only in CI, native-backend approval covered by test_cross_platform)")
        print("== 5. Replay Rejection & Session Revocation ==")
        # Send a replayed sequence number 0 -> host must kick client
        replay_iv = struct.pack(">Q", 0) + os.urandom(4)
        replay_ct = AESGCM(c2h).encrypt(replay_iv, b'{"t":"ping"}', struct.pack(">Q", 0))
        await cli.send_json({"t": "e2ee_frame", "seq": 0, "iv": base64.b64encode(replay_iv).decode(), "ct": base64.b64encode(replay_ct).decode()})
        # Read until the transport-level relay_error kick; other platforms'
        # native-RFB teardown can queue an extra frame ahead of it (the
        # single-message drain after vnc_stop is not guaranteed to leave
        # the stream perfectly aligned there). First read matches on Linux.
        kick = {}
        for _ in range(6):
            try:
                kick = await cli.recv_json(timeout=3)
            except (asyncio.TimeoutError, EOFError):
                break
            if kick.get("t") == "relay_error":
                break
        check("replayed E2EE frame triggers host kick", kick.get("t") == "relay_error")
        cli.close()

        # Verify relay stats show frames relayed
        _, rhealth, _ = http_req(RELAY_HTTP, "GET", "/health")
        check("relay /health reports relayed frames", rhealth.get("frames_relayed", 0) > 0)

    finally:
        app_proc.terminate()
        relay_proc.terminate()
        for p in (app_proc, relay_proc):
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        shutil.rmtree(data_dir, ignore_errors=True)
        shutil.rmtree(mock_bin, ignore_errors=True)

    print(f"\n{PASS} passed, {FAIL} failed")
    return FAIL == 0


def test_relay_integration():
    assert asyncio.run(run_tests())


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_tests()) else 1)
