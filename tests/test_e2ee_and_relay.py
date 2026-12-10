#!/usr/bin/env python3
"""Test Authenticated End-to-End Encryption (E2EE) and Zero-Trust Relay Server."""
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
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, ed25519  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: E402


def run_e2ee_and_relay_checks():
    tmp_data = tempfile.mkdtemp(prefix="rdx-e2ee-test-")
    os.environ["RDX_DATA"] = tmp_data

    from server.e2ee import E2EESession, _b64u, _unb64u  # noqa: E402
    from server.relay_client import unwrap_e2ee_frame, wrap_e2ee_frame  # noqa: E402

    PASS = FAIL = 0

    def check(name, cond, extra=""):
        nonlocal PASS, FAIL
        if cond:
            PASS += 1
            print(f"  PASS  {name}")
        else:
            FAIL += 1
            print(f"  FAIL  {name}  {extra}")

    try:
        print("== 1. E2EE Key Exchange, Signature Verification & Zero-Trust Confidentiality ==")
        host_sess = E2EESession()
        client_priv = ec.generate_private_key(ec.SECP256R1())
        client_pub_raw = client_priv.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        hs = host_sess.handshake(_b64u(client_pub_raw))

        # Client verifies host Ed25519 signature over (host_eph || client_eph || nonce)
        host_id_pub = ed25519.Ed25519PublicKey.from_public_bytes(_unb64u(hs["host_id_pub"]))
        host_eph_raw = _unb64u(hs["host_eph_pub"])
        nonce = _unb64u(hs["nonce"])
        transcript = host_eph_raw + client_pub_raw + nonce
        sig_ok = True
        try:
            host_id_pub.verify(_unb64u(hs["sig"]), transcript)
        except Exception:
            sig_ok = False
        check("client verifies host Ed25519 identity signature", sig_ok)

        # Client derives identical keys + SAS
        host_eph_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), host_eph_raw)
        shared = client_priv.exchange(ec.ECDH(), host_eph_pub)
        salt = hashlib.sha256(nonce + client_pub_raw + host_eph_raw).digest()
        c_h2c = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"rdx-e2ee-h2c-v1").derive(shared)
        c_c2h = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"rdx-e2ee-c2h-v1").derive(shared)
        sas_num = struct.unpack(">I", hashlib.sha256(shared + transcript).digest()[:4])[0] % 1_000_000
        check("host and client derive identical SAS verification code", f"{sas_num:06d}" == hs["sas"])

        # Host encrypts sensitive remote desktop / keystroke frame
        secret_msg = {"type": "vnc_key", "text": "super-secret-password-123"}
        wire_json = wrap_e2ee_frame(host_sess, secret_msg)
        check("wire frame does not contain plaintext", "super-secret-password-123" not in wire_json)

        # Client decrypts frame
        wire = json.loads(wire_json)
        pt = AESGCM(c_h2c).decrypt(base64.b64decode(wire["iv"]), base64.b64decode(wire["ct"]), struct.pack(">Q", wire["seq"]))
        check("client decrypts host frame accurately", json.loads(pt.decode()) == secret_msg)

        # Client -> Host encrypted frame + anti-replay check
        c_seq = 0
        c_iv = struct.pack(">Q", c_seq) + os.urandom(4)
        c_ct = AESGCM(c_c2h).encrypt(c_iv, b'{"cmd":"ping"}', struct.pack(">Q", c_seq))
        c_frame = {"seq": c_seq, "iv": base64.b64encode(c_iv).decode(), "ct": base64.b64encode(c_ct).decode()}
        check("host decrypts client frame", unwrap_e2ee_frame(host_sess, c_frame) == {"cmd": "ping"})

        replayed = False
        try:
            unwrap_e2ee_frame(host_sess, c_frame)
            replayed = True
        except ValueError:
            replayed = False
        check("host rejects replayed E2EE frame", not replayed)

        print("== 2. Standalone Relay Server Health Check ==")
        RELAY_PORT = 8797
        relay_proc = subprocess.Popen(
            [sys.executable, str(ROOT / "src" / "relay" / "relay_server.py"), "--host", "127.0.0.1", "--port", str(RELAY_PORT)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            ok = False
            for _ in range(30):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{RELAY_PORT}/health", timeout=0.5) as r:
                        j = json.loads(r.read())
                        ok = j.get("ok") is True and j.get("service") == "remotelydex-relay" and j.get("version") == "1.0.2"
                        break
                except Exception:
                    time.sleep(0.2)
            check("standalone relay server starts and passes /health", ok)
        finally:
            relay_proc.terminate()
            try:
                relay_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                relay_proc.kill()
    finally:
        shutil.rmtree(tmp_data, ignore_errors=True)

    print(f"\n{PASS} passed, {FAIL} failed")
    return FAIL == 0


def test_e2ee_and_relay():
    assert run_e2ee_and_relay_checks()


if __name__ == "__main__":
    sys.exit(0 if run_e2ee_and_relay_checks() else 1)
