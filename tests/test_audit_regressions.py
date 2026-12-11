#!/usr/bin/env python3
"""Regression tests for RemotelyDEX v2.0.2 security, E2EE, desktop authorization, and operational fixes."""
import asyncio
import hashlib
import json
import os
import pathlib
import shutil
import sqlite3
import struct
import subprocess
import sys
import socket
import tempfile

def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, ed25519  # noqa: E402
from wsproto import WSConnection  # noqa: E402
from wsproto.connection import ConnectionType  # noqa: E402
from wsproto.events import CloseConnection, Message, Request, TextMessage  # noqa: E402


def run_audit_regressions():
    PASS = FAIL = 0

    def check(name, cond, extra=""):
        nonlocal PASS, FAIL
        if cond:
            PASS += 1
            print(f"  PASS  {name}")
        else:
            FAIL += 1
            print(f"  FAIL  {name}  {extra}")

    print("== 1. Phase 1 (E2EE): Strict Pinning, ECDSA Binding, Local SAS & Key-Corruption Fail-Closed ==")
    node_script = r'''
import assert from 'node:assert/strict';
import { webcrypto } from 'node:crypto';
if (!globalThis.crypto) globalThis.crypto = webcrypto;
const { E2EEClient, extractPinnedFingerprintFromHash, extractPinnedEcdsaFingerprintFromHash } = await import(process.env.RDX_E2EE_MJS);

// Test 1: Fail-closed when host_id_pub or sig is missing
const c1 = new E2EEClient();
await c1.init();
await assert.rejects(() => c1.completeHandshake({ host_eph_pub: 'AA==', nonce: 'AA==' }), /missing/i);

const vec = JSON.parse(process.env.RDX_E2EE_VEC);
const privKey = await crypto.subtle.importKey('pkcs8', Buffer.from(vec.client_priv_b64u, 'base64url'), { name: 'ECDH', namedCurve: 'P-256' }, false, ['deriveBits']);

// Test 2: Valid pinned handshake
const c2 = new E2EEClient();
c2.kp = { privateKey: privKey };
c2.pubRaw = Buffer.from(vec.client_pub_b64u, 'base64url');
const memStore = new Map();
const fakeStorage = { getItem: k => memStore.get(k) ?? null, setItem: (k, v) => memStore.set(k, v) };

const sas = await c2.completeHandshake(vec.resp, vec.client_id, {
  expectedFingerprint: vec.fp,
  expectedEcdsaFingerprint: vec.ecfp,
  hostId: 'rdx-test12345678',
  storage: fakeStorage,
});
assert.equal(sas, vec.resp.sas);
assert.equal(c2.hostVerified, true);
assert.equal(c2.hostFingerprint, vec.fp);

// Test 3: Tampered SAS from server MUST be rejected
const c3 = new E2EEClient();
c3.kp = { privateKey: privKey };
c3.pubRaw = Buffer.from(vec.client_pub_b64u, 'base64url');
const badSasResp = { ...vec.resp, sas: '999999' === vec.resp.sas ? '000000' : '999999' };
await assert.rejects(() => c3.completeHandshake(badSasResp, vec.client_id, { expectedFingerprint: vec.fp }), /SAS/i);

// Test 4: Wrong pinned fingerprint MUST be rejected
const c4 = new E2EEClient();
c4.kp = { privateKey: privKey };
c4.pubRaw = Buffer.from(vec.client_pub_b64u, 'base64url');
await assert.rejects(() => c4.completeHandshake(vec.resp, vec.client_id, { expectedFingerprint: '0000:0000:0000:0000:0000:0000:0000:0000' }), /full 64-character/i);

// Test 5: TOFU key change detection in storage
fakeStorage.setItem('rdx_host_fp_rdx-test12345678', 'AAAA:BBBB:CCCC:DDDD:EEEE:FFFF:1111:2222:3333:4444:5555:6666:7777:8888:9999:0000');
const c5 = new E2EEClient();
c5.kp = { privateKey: privKey };
c5.pubRaw = Buffer.from(vec.client_pub_b64u, 'base64url');
await assert.rejects(() => c5.completeHandshake(vec.resp, vec.client_id, { hostId: 'rdx-test12345678', storage: fakeStorage }), /changed/i);

// Test 6: Unpinned first-time pairing (no expectedFingerprint AND no stored pin) MUST reject
const emptyStore = new Map();
const emptyStorage = { getItem: k => emptyStore.get(k) ?? null, setItem: (k, v) => emptyStore.set(k, v) };
const c6 = new E2EEClient();
c6.kp = { privateKey: privKey };
c6.pubRaw = Buffer.from(vec.client_pub_b64u, 'base64url');
await assert.rejects(() => c6.completeHandshake(vec.resp, vec.client_id, { hostId: 'rdx-unpinned99', storage: emptyStorage }), /fingerprint|pin/i);

// Test 7: Hash extractor parses both #fp= and #ecfp=
const h = `#fp=${vec.fp}&ecfp=${vec.ecfp}`;
assert.equal(extractPinnedFingerprintFromHash(h), vec.fp);
assert.equal(extractPinnedEcdsaFingerprintFromHash(h), vec.ecfp);

// Test 8: Tampered ecdsa_bind_sig MUST be rejected
const c8 = new E2EEClient();
c8.kp = { privateKey: privKey };
c8.pubRaw = Buffer.from(vec.client_pub_b64u, 'base64url');
const badBindResp = { ...vec.resp, ecdsa_bind_sig: 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA' };
await assert.rejects(() => c8.completeHandshake(badBindResp, vec.client_id, { expectedFingerprint: vec.fp }), /binding|signature/i);

console.log('NODE_E2EE_OK');
'''

    tmp_vec_dir = tempfile.mkdtemp(prefix="rdx-reg-e2ee-")
    os.environ["RDX_DATA"] = tmp_vec_dir
    from server.e2ee import E2EESession, _b64u, host_fingerprint, host_ecdsa_fingerprint  # noqa: E402
    from server.security import (  # noqa: E402
        _totp_at,
        encrypt_totp_secret,
        decrypt_totp_secret,
        generate_backup_codes,
        _load_totp_key,
    )

    sess = E2EESession()
    c_priv = ec.generate_private_key(ec.SECP256R1())
    c_pub_raw = c_priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    resp = sess.handshake(_b64u(c_pub_raw), client_id="cid-1")
    c_priv_der = c_priv.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    vec = {
        "client_priv_b64u": _b64u(c_priv_der),
        "client_pub_b64u": _b64u(c_pub_raw),
        "client_id": "cid-1",
        "resp": resp,
        "fp": host_fingerprint(),
        "ecfp": host_ecdsa_fingerprint(),
    }
    e2ee_mjs = Path(tmp_vec_dir) / "e2ee.mjs"
    e2ee_mjs.write_text((ROOT / "src/web/assets/e2ee.js").read_text())
    node_res = subprocess.run(
        ["node", "--input-type=module", "-e", node_script],
        cwd=str(ROOT),
        env=dict(os.environ, RDX_E2EE_VEC=json.dumps(vec), RDX_E2EE_MJS=e2ee_mjs.as_uri()),
        capture_output=True, text=True,
    )
    check("e2ee.js enforces #fp=, rejects unpinned pairing, checks ecdsa_bind_sig, and verifies SAS", node_res.returncode == 0 and "NODE_E2EE_OK" in node_res.stdout, node_res.stderr)
    check("e2ee handshake includes ECDSA P-256 fallback & Ed25519 binding signature", bool(resp.get("host_ecdsa_pub")) and bool(resp.get("sig_ecdsa")) and bool(resp.get("ecdsa_bind_sig")))

    # Browser E2EERelayTransport approval state machine test (pending -> cancel, pending -> reject, pending -> approve -> vnc_ready -> vnc_data, host disconnect)
    tx_node_script = r'''
import assert from 'node:assert/strict';
import { webcrypto } from 'node:crypto';
if (!globalThis.crypto) globalThis.crypto = webcrypto;
const { E2EERelayTransport } = await import(process.env.RDX_E2EE_MJS);

function makeTransport() {
  const tx = new E2EERelayTransport();
  const sent = [];
  tx.ws = { readyState: 1, close() { this.readyState = 3; } };
  tx.e2ee = { established: true };
  tx.sendEncrypted = async obj => { sent.push(obj); };
  const emit = inner => {
    if (inner.t === 'vnc_data' && tx._vncSock) {
      const bin = Buffer.from(inner.b64, 'base64');
      tx._vncSock._deliver(new Uint8Array(bin));
    } else {
      for (const fn of [...tx.listeners]) fn(inner);
    }
  };
  return { tx, sent, emit };
}

// A. Pending -> User Cancel sends vnc_cancel_approval and never fires onopen
{
  const { tx, sent, emit } = makeTransport();
  const states = [];
  let opened = false;
  const sock = tx.createVncSocket({ onapproval: ev => states.push(ev.status) });
  sock.onopen = () => { opened = true; };
  await new Promise(r => setTimeout(r, 10));
  assert.equal(sent[0].t, 'vnc_start');
  emit({ t: 'vnc_approval_required', request_id: 'r1', expires_in: 60 });
  assert.deepEqual(states, ['pending']);
  assert.equal(opened, false);
  sock.close();
  await new Promise(r => setTimeout(r, 10));
  assert.equal(sent[1].t, 'vnc_cancel_approval');
  assert.equal(opened, false);
}

// B. Pending -> Rejected fires onapproval('rejected') and onerror
{
  const { tx, emit } = makeTransport();
  const states = [];
  let errMsg = '';
  const sock = tx.createVncSocket({ onapproval: ev => states.push(ev.status) });
  sock.onerror = e => { errMsg = e.message; };
  await new Promise(r => setTimeout(r, 10));
  emit({ t: 'vnc_approval_required', request_id: 'r2', expires_in: 60 });
  emit({ t: 'vnc_approval_result', request_id: 'r2', approved: false, status: 'rejected', error: 'Denied by owner' });
  assert.deepEqual(states, ['pending', 'rejected']);
  assert.match(errMsg, /Denied by owner/);
}

// C. Pending -> Approved -> vnc_ready -> vnc_data (with early buffer flush)
{
  const { tx, emit } = makeTransport();
  const states = [];
  let opened = false;
  const frames = [];
  const sock = tx.createVncSocket({ onapproval: ev => states.push(ev.status) });
  sock.onopen = () => { opened = true; };
  sock.onmessage = ev => { frames.push(Buffer.from(ev.data).toString('utf8')); };
  await new Promise(r => setTimeout(r, 10));
  emit({ t: 'vnc_approval_required', request_id: 'r3', expires_in: 60 });
  emit({ t: 'vnc_approval_result', request_id: 'r3', approved: true, status: 'approved' });
  // Simulate early vnc_data arriving right before vnc_ready
  emit({ t: 'vnc_data', b64: Buffer.from('RFB 003.008\n').toString('base64') });
  assert.equal(opened, false);
  emit({ t: 'vnc_ready', password: 'pw' });
  assert.deepEqual(states, ['pending', 'approved']);
  assert.equal(opened, true);
  assert.deepEqual(frames, ['RFB 003.008\n']);
}

// D. Host disconnect while awaiting approval triggers onerror
{
  const { tx, emit } = makeTransport();
  let errMsg = '';
  const sock = tx.createVncSocket();
  sock.onerror = e => { errMsg = e.message; };
  await new Promise(r => setTimeout(r, 10));
  emit({ t: 'vnc_approval_required', request_id: 'r4', expires_in: 60 });
  sock._handleClose({ code: 1006 });
  assert.match(errMsg, /Host disconnected/i);
}

console.log('NODE_APPROVAL_TX_OK');
'''
    tx_res = subprocess.run(
        ["node", "--input-type=module", "-e", tx_node_script],
        cwd=str(ROOT),
        env=dict(os.environ, RDX_E2EE_MJS=e2ee_mjs.as_uri()),
        capture_output=True, text=True, timeout=10,
    )
    check("E2EERelayTransport handles approval pending/cancel/reject/approve/disconnect", tx_res.returncode == 0 and "NODE_APPROVAL_TX_OK" in tx_res.stdout, tx_res.stderr + tx_res.stdout)

    # TOTP encryption at rest & key-corruption fail-closed in a fresh isolated subprocess (RDX_DATA set before config import)
    totp_iso_dir = tempfile.mkdtemp(prefix="rdx-totp-iso-")
    totp_probe = """
import os, pathlib, sys
sys.path.insert(0, str(pathlib.Path("src").resolve()))
from server.config import TOTP_ENC_KEY_PATH
from server.security import encrypt_totp_secret, decrypt_totp_secret, _load_totp_key

assert str(TOTP_ENC_KEY_PATH).startswith(os.environ["RDX_DATA"]), f"stale config path: {TOTP_ENC_KEY_PATH}"

# 1. Missing key on decrypt must fail without creating a replacement key
try:
    decrypt_totp_secret("enc:v1:AAAA")
    raise AssertionError("expected RuntimeError on missing key")
except RuntimeError:
    pass
assert not TOTP_ENC_KEY_PATH.exists(), "missing key must not be auto-created during decrypt"

# 2. Valid encrypt/decrypt round-trip
enc = encrypt_totp_secret("JBSWY3DPEHPK3PXP")
assert enc.startswith("enc:v1:") and "JBSWY3DPEHPK3PXP" not in enc
assert decrypt_totp_secret(enc) == "JBSWY3DPEHPK3PXP"

# 3. Invalid key length (16 bytes instead of 32) must fail closed without overwriting
TOTP_ENC_KEY_PATH.write_bytes(b"short_16_bytes!!")
try:
    _load_totp_key(create=True)
    raise AssertionError("expected RuntimeError on 16-byte key")
except RuntimeError:
    pass
assert TOTP_ENC_KEY_PATH.read_bytes() == b"short_16_bytes!!"

# 4. Corrupted key text + decrypt failure must fail closed without overwriting
TOTP_ENC_KEY_PATH.write_text("CORRUPTED_KEY_DATA")
for fn in (lambda: _load_totp_key(create=True), lambda: decrypt_totp_secret(enc)):
    try:
        fn()
        raise AssertionError("expected RuntimeError on corrupted key")
    except RuntimeError:
        pass
assert TOTP_ENC_KEY_PATH.read_text() == "CORRUPTED_KEY_DATA"
print("TOTP_ISO_OK")
"""
    totp_res = subprocess.run(
        [sys.executable, "-c", totp_probe],
        cwd=str(ROOT),
        env=dict(os.environ, RDX_DATA=totp_iso_dir),
        capture_output=True, text=True, timeout=10,
    )
    shutil.rmtree(totp_iso_dir, ignore_errors=True)
    check("isolated TOTP key test (missing, 16-byte, corrupted, decrypt fail-closed)", totp_res.returncode == 0 and "TOTP_ISO_OK" in totp_res.stdout, totp_res.stderr + totp_res.stdout)

    bcodes = generate_backup_codes(4)
    check("backup codes >= 10 chars (XXXX-XXXX-XXXX)", all(len(c.replace("-", "")) >= 10 for c in bcodes))
    shutil.rmtree(tmp_vec_dir, ignore_errors=True)

    print("== 2. Phase 1 (Relay): Persistent Pinned Keys & Fail-Closed on Corrupt Storage ==")
    relay_dir = Path(tempfile.mkdtemp(prefix="rdx-rkeys-"))
    relay_keys_file = relay_dir / "keys.json"
    RELAY_PORT = _free_port()
    r1 = subprocess.Popen(
        [sys.executable, str(ROOT / "src" / "relay" / "relay_server.py"), "--host", "127.0.0.1", "--port", str(RELAY_PORT)],
        env=dict(os.environ, RDX_RELAY_KEYS_FILE=str(relay_keys_file)),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(30):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{RELAY_PORT}/health", timeout=0.5)
                break
            except Exception:
                time.sleep(0.15)

        async def reg_host(priv_key, hid):
            r, w = await asyncio.open_connection("127.0.0.1", RELAY_PORT)
            ws = WSConnection(ConnectionType.CLIENT)
            w.write(ws.send(Request(host=f"127.0.0.1:{RELAY_PORT}", target=f"/relay/host/{hid}")))
            await w.drain()
            buf = ""

            async def recv_j():
                nonlocal buf
                while True:
                    ch = await r.read(4096)
                    if not ch:
                        raise EOFError()
                    ws.receive_data(ch)
                    for ev in ws.events():
                        if isinstance(ev, TextMessage):
                            buf += ev.data
                            if ev.message_finished:
                                out = json.loads(buf)
                                buf = ""
                                return out
            chal = await recv_j()
            tr = f"rdx-relay-host-auth-v1|{hid}|{chal['nonce']}|{chal['exp']}".encode()
            pub_b = priv_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            w.write(ws.send(Message(data=json.dumps({
                "t": "auth_response",
                "host_id_pub": _b64u(pub_b),
                "sig": _b64u(priv_key.sign(tr)),
            }))))
            await w.drain()
            res = await recv_j()
            w.close()
            return res

        k_orig = ed25519.Ed25519PrivateKey.generate()
        k_other = ed25519.Ed25519PrivateKey.generate()
        res1 = asyncio.run(reg_host(k_orig, "rdx-abcdef123456"))
        check("first host registration pins key to disk", res1.get("t") == "auth_ok" and relay_keys_file.exists())
    finally:
        r1.terminate()
        r1.wait(timeout=5)

    r2 = subprocess.Popen(
        [sys.executable, str(ROOT / "src" / "relay" / "relay_server.py"), "--host", "127.0.0.1", "--port", str(RELAY_PORT)],
        env=dict(os.environ, RDX_RELAY_KEYS_FILE=str(relay_keys_file)),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(30):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{RELAY_PORT}/health", timeout=0.5)
                break
            except Exception:
                time.sleep(0.15)
        res2 = asyncio.run(reg_host(k_other, "rdx-abcdef123456"))
        check("relay rejects different key after restart (H5)", res2.get("t") == "auth_error")
    finally:
        r2.terminate()
        r2.wait(timeout=5)

    # Corrupted pinned keys file must cause relay to fail closed on startup
    relay_keys_file.write_text("{CORRUPTED_JSON")
    r_bad = subprocess.run(
        [sys.executable, str(ROOT / "src" / "relay" / "relay_server.py"), "--host", "127.0.0.1", "--port", str(RELAY_PORT)],
        env=dict(os.environ, RDX_RELAY_KEYS_FILE=str(relay_keys_file)),
        capture_output=True, text=True, timeout=5,
    )
    check("relay fails closed when pinned keys file is corrupted", r_bad.returncode != 0)
    shutil.rmtree(relay_dir, ignore_errors=True)

    print("== 3. Phase 2 (RFB Filter): View-Only & Desktop Lock Enforcement ==")
    from server.desktop import RfbClientFilter  # noqa: E402
    class _DummyDesk:
        def __init__(self, blocked):
            self.blocked = blocked
            self.touched = 0
        def is_input_blocked(self):
            return self.blocked
        def touch_activity(self):
            self.touched += 1
    rfb_hs = b"RFB 003.008\n" + b"\x01" + b"\x01"  # version + None auth + shared client_init
    key_evt = struct.pack(">BBHI", 4, 1, 0, 0x61)
    ptr_evt = struct.pack(">BBHH", 5, 1, 100, 200)
    cut_evt = struct.pack(">B3sI", 6, b"\x00\x00\x00", 3) + b"abc"
    fb_req = struct.pack(">BBHHHH", 3, 1, 0, 0, 800, 600)
    rfb = RfbClientFilter(_DummyDesk(True))
    filtered = rfb.filter_bytes(rfb_hs + key_evt + ptr_evt + cut_evt + fb_req)
    check("RfbClientFilter drops KeyEvent/PointerEvent/ClientCutText when blocked, keeps FramebufferUpdateRequest", filtered == rfb_hs + fb_req and rfb.dropped_count == 3)
    d_open = _DummyDesk(False)
    rfb_open = RfbClientFilter(d_open)
    check("RfbClientFilter passes input when unlocked & writable", rfb_open.filter_bytes(rfb_hs + key_evt + ptr_evt) == (rfb_hs + key_evt + ptr_evt) and d_open.touched == 2)

    print("== 4. Phases 1-5 Server API: MFA Reauth, WebAuthn Host, Approvals, Lock, Checkup, Perf, Backup & Recovery ==")
    APP_PORT = _free_port()
    BASE = f"http://127.0.0.1:{APP_PORT}"
    data_dir = tempfile.mkdtemp(prefix="rdx-reg-app-")
    app_proc = subprocess.Popen(
        [sys.executable, str(ROOT / "src" / "server" / "app.py")],
        env=dict(os.environ, RDX_DATA=data_dir, RDX_PORT=str(APP_PORT), RDX_DRY_POWER="1", RDX_OFFLINE_TEST="1", RDX_HOST="127.0.0.1"),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    def req(method, path, body=None, cookie=None, headers=None, raw_bytes=False):
        h = {"X-RDX": "1", "Content-Type": "application/json", "Origin": BASE, "Host": f"127.0.0.1:{APP_PORT}"}
        if headers:
            h.update(headers)
        if cookie:
            h["Cookie"] = f"rdx={cookie}"
        r = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers=h)
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                ck = ""
                for k, v in resp.headers.items():
                    if k.lower() == "set-cookie" and "rdx=" in v:
                        ck = v.split("rdx=", 1)[1].split(";", 1)[0]
                ct = resp.headers.get("Content-Type", "")
                raw = resp.read()
                if raw_bytes:
                    return resp.status, raw, dict(resp.headers), ck
                return resp.status, (json.loads(raw) if "json" in ct else raw.decode(errors="ignore")), dict(resp.headers), ck
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                j = json.loads(raw)
            except Exception:
                j = raw.decode(errors="ignore")
            return e.code, j, dict(e.headers), ""

    try:
        for _ in range(40):
            try:
                urllib.request.urlopen(BASE + "/api/state", timeout=0.5)
                break
            except Exception:
                time.sleep(0.15)

        sec = (Path(data_dir) / "setup-secret").read_text().strip()
        s, j, h, cookie = req("POST", "/api/setup", {"username": "alice", "display": "Alice", "password": "correct horse battery", "setup_secret": sec})
        check("setup succeeds", s == 200 and bool(cookie))

        # Health details & HSTS on trusted X-Forwarded-Proto
        s, hinfo, h_https, _ = req("GET", "/api/health", headers={"X-Forwarded-Proto": "https"})
        check("/api/health exposes version only pre-auth", s == 200 and hinfo.get("ok") is True and set(hinfo) == {"ok", "version"})
        s, dinfo, _, _ = req("GET", "/api/diagnostics", cookie=cookie)
        check("/api/diagnostics requires auth and returns details", s == 200 and "disk_free_gb" in dinfo and "hostname" in dinfo)
        check("HSTS header set when trusted HTTPS", "max-age=" in {k.lower(): v for k, v in h_https.items()}.get("strict-transport-security", ""))

        # WebAuthn untrusted Host rejection (with matching Origin so it reaches _webauthn_rp_id)
        s_wa, _, _, _ = req("POST", "/api/webauthn/register/options", {}, cookie=cookie, headers={"Host": "evil.attacker.example:8806", "Origin": "http://evil.attacker.example:8806"})
        check("WebAuthn rejects untrusted Host header (400/403)", s_wa in (400, 403))

        # MFA setup + reauth + disable requires TOTP
        s, mfa_s, _, _ = req("POST", "/api/mfa/setup", {}, cookie=cookie)
        # Fresh step per attempt (see test_core_security_and_api.py): runner
        # VM clock corrections >30s exceed verify_totp's +-1 window.
        s, mfa_en, ck_after_mfa = 0, {}, None
        for _ in range(3):
            s, mfa_en, _, ck_after_mfa = req("POST", "/api/mfa/enable", {"code": _totp_at(mfa_s["secret"], int(time.time() // 30))}, cookie=cookie)
            if s == 200:
                break
        cookie = ck_after_mfa or cookie
        check("MFA enable succeeds and rotates session", s == 200 and len(mfa_en.get("backup_codes", [])) == 8, f"status={s} body={str(mfa_en)[:120]}")

        s_re_mfa, _, _, _ = req("POST", "/api/mfa/setup", {}, cookie=cookie)
        check("MFA setup replacement rejected without password + current code", s_re_mfa in (400, 401, 403))

        s_dis_no_code, _, _, _ = req("POST", "/api/mfa/disable", {"password": "correct horse battery"}, cookie=cookie)
        check("MFA disable rejected without totp_code/backup code", s_dis_no_code in (400, 401, 403))

        s_dis_ok, _, _, ck_after_dis = req("POST", "/api/mfa/disable", {"password": "correct horse battery", "totp_code": (mfa_en.get("backup_codes") or [""])[0]}, cookie=cookie)
        cookie = ck_after_dis or cookie
        check("MFA disable succeeds with valid backup code", s_dis_ok == 200)
        s_l2, _, _, c2 = req("POST", "/api/login", {"username": "alice", "password": "correct horse battery"})

        # C2: Per-username rate limiting even if X-Forwarded-For rotates + persisted in DB
        for i in range(4):
            req("POST", "/api/login", {"username": "alice", "password": "wrong"}, headers={"X-Forwarded-For": f"203.0.113.{i+10}"})
        s_rl, _, _, _ = req("POST", "/api/login", {"username": "alice", "password": "wrong"}, headers={"X-Forwarded-For": "203.0.113.99"})
        check("per-username rate limit triggers despite rotating X-Forwarded-For (C2)", s_rl == 429)

        db_rl = sqlite3.connect(Path(data_dir) / "remotelydex.db")
        rl_rows = db_rl.execute("SELECT COUNT(*) FROM rate_limits WHERE key LIKE '%alice%'").fetchone()[0]
        db_rl.close()
        check("rate limit persisted in SQLite rate_limits table", rl_rows >= 1)

        # Phase 3: Security Checkup (7 checks), Notifications, Performance Test, SQLite DB Backup
        s, chk, _, _ = req("GET", "/api/security/checkup", cookie=cookie)
        check("/api/security/checkup returns 7+ checks and warnings", s == 200 and len(chk.get("items", [])) >= 7 and "warnings" in chk)

        s, notif, _, _ = req("PUT", "/api/notifications/settings", {"notify_new_device": True, "notify_failed_login": True}, cookie=cookie)
        check("/api/notifications/settings updates cleanly", s == 200 and notif.get("notify_new_device") is True)

        s, perf, _, _ = req("GET", "/api/performance/test", cookie=cookie)
        check("/api/performance/test returns real host metrics & sample timing", s == 200 and "server_sample_ms" in perf and "memory_used_mb" in perf)

        s, db_bytes, _, _ = req("POST", "/api/backup/database", {"password": "correct horse battery"}, cookie=cookie, raw_bytes=True)
        check("/api/backup/database returns valid SQLite 3 database", s == 200 and db_bytes[:16] == b"SQLite format 3\x00")

        # Phase 2: Desktop settings, approval gate, and lock/unlock
        s, vnc_set, _, _ = req("POST", "/api/vnc/desktop/settings", {"view_only": True, "require_approval": True, "cursor_mode": "arrow", "idle_lock_min": 5}, cookie=cookie)
        check("desktop protection settings persisted (view_only, require_approval, cursor_mode)", s == 200 and vnc_set.get("desktop", {}).get("require_approval") is True and vnc_set.get("desktop", {}).get("cursor_mode") == "arrow")

        # Fresh unapproved login c2 requests desktop start -> gated by approval; trusted session cookie approves with password
        s_app, app_j, _, _ = req("POST", "/api/vnc/desktop/start", {}, cookie=c2)
        check("desktop start gated by server-side approval (403 approval_required)", s_app == 403 and isinstance(app_j, dict) and app_j.get("approval_required") is True and bool(app_j.get("request_id")))
        rid = app_j.get("request_id", "") if isinstance(app_j, dict) else ""
        if rid:
            s_self_app, _, _, _ = req("POST", f"/api/desktop/approvals/{rid}/approve", {"password": "correct horse battery"}, cookie=c2)
            check("desktop connection self-approval rejected (403)", s_self_app == 403)
            s_ok_app, _, _, _ = req("POST", f"/api/desktop/approvals/{rid}/approve", {"password": "correct horse battery"}, cookie=cookie)
            check("desktop connection approval by trusted session succeeds", s_ok_app == 200)

        s_lk, lk_j, _, _ = req("POST", "/api/desktop/lock", {}, cookie=cookie)
        check("desktop lock endpoint sets locked=True", s_lk == 200 and lk_j.get("desktop", {}).get("locked") is True)
        s_ulk_bad, _, _, _ = req("POST", "/api/desktop/unlock", {"password": "wrong"}, cookie=cookie)
        check("desktop unlock rejects wrong password (403)", s_ulk_bad == 403)
        s_ulk, ulk_j, _, _ = req("POST", "/api/desktop/unlock", {"password": "correct horse battery"}, cookie=cookie)
        check("desktop unlock succeeds with password and sets locked=False", s_ulk == 200 and ulk_j.get("desktop", {}).get("locked") is False)

        # F9: idle browser session expires without activity; absolute expiry untouched
        db_i = sqlite3.connect(Path(data_dir) / "remotelydex.db")
        tok_h = hashlib.sha256(c2.encode("utf-8")).hexdigest()
        db_i.execute("UPDATE sess SET seen=0 WHERE tok=?", (tok_h,))
        db_i.commit()
        db_i.close()
        s_idle, idle_j, _, _ = req("GET", "/api/state", cookie=c2)
        check("idle session expires and is treated as unauthenticated", s_idle == 200 and idle_j.get("authed") is not True)
        s_live, live_j, _, _ = req("GET", "/api/state", cookie=cookie)
        check("active session unaffected by another session's idle expiry", s_live == 200 and live_j.get("authed") is True)

        # F12: avatar upload limit matches handler (1.5 MB), not the generic 1 MB
        from server.main import _max_body_limit
        check("avatar body limit covers 1.5 MB handler", _max_body_limit("/api/profile/avatar") == 1_600_000 and _max_body_limit("/api/other") == 1_048_576)

        # F11: terminal dimensions are bounded integers
        from server.relay_client import _bounded_int
        check("terminal size parser bounds malformed/oversized values", _bounded_int("abc", 80, 20, 500) == 80 and _bounded_int("99999", 80, 20, 500) == 500 and _bounded_int("120", 80, 20, 500) == 120)

        # Phase 5: recover-owner.py --check on v2.0.2 DB
        rec_res = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "recover-owner.py"), "--db", str(Path(data_dir) / "remotelydex.db"), "--check"],
            capture_output=True, text=True, timeout=5,
        )
        check("tools/recover-owner.py --check succeeds on v2.0.2 schema", rec_res.returncode == 0 and "CHECK PASSED" in rec_res.stdout, rec_res.stderr + rec_res.stdout)

        # Version consistency check across server, relay, and frontend About screen
        from server.config import VERSION as SRV_VER
        relay_src = (ROOT / "src" / "relay" / "relay_server.py").read_text()
        appjs_src = (ROOT / "src" / "web" / "assets" / "app.js").read_text()
        check(
            "version consistency across server, relay, and frontend About (1.0.3)",
            SRV_VER == "1.0.3"
            and '"version": "1.0.3"' in relay_src
            and "<span>Version</span><b>1.0.3</b>" in appjs_src,
        )

        # H4: Active Terminal WebSocket closes when session is revoked!
        s, term_j, _, _ = req("POST", "/api/terminals", {"name": "ws-rev-test", "cols": 80, "rows": 24}, cookie=cookie)
        tid = term_j["id"]

        _, tk_j, _, _ = req("GET", "/api/ws-ticket?scope=term", cookie=cookie)
        ws_tk = tk_j.get("ticket", "")

        async def test_ws_revoke():
            r, w = await asyncio.open_connection("127.0.0.1", APP_PORT)
            ws = WSConnection(ConnectionType.CLIENT)
            w.write(ws.send(Request(
                host=f"127.0.0.1:{APP_PORT}",
                target=f"/ws/term/{tid}?ticket={ws_tk}",
                extra_headers=[(b"Cookie", f"rdx={cookie}".encode()), (b"Origin", BASE.encode())],
            )))
            await w.drain()
            req("POST", "/api/security/lockdown", {"password": "correct horse battery"}, cookie=cookie)
            closed_code = None
            for _ in range(25):
                try:
                    chunk = await asyncio.wait_for(r.read(4096), timeout=0.5)
                    if not chunk:
                        closed_code = 1000
                        break
                    ws.receive_data(chunk)
                    for ev in ws.events():
                        if isinstance(ev, CloseConnection):
                            closed_code = ev.code
                            break
                    if closed_code is not None:
                        break
                except asyncio.TimeoutError:
                    continue
            w.close()
            return closed_code

        ws_code = asyncio.run(test_ws_revoke())
        check("active WS closes on session revocation / lockdown (H4)", ws_code == 4401, f"got {ws_code}")

    finally:
        app_proc.terminate()
        app_proc.wait(timeout=5)
        shutil.rmtree(data_dir, ignore_errors=True)

    print(f"\n{PASS} passed, {FAIL} failed")
    return FAIL == 0


def test_audit_regressions():
    assert run_audit_regressions()


if __name__ == "__main__":
    sys.exit(0 if run_audit_regressions() else 1)
