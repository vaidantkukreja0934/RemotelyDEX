"""WebAuthn / Passkey registration and assertion verification using cryptography."""
import base64
import hashlib
import json
import secrets
import struct
import time
from typing import Any, Dict, Optional, Tuple

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa, utils


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def unb64u(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode(s + pad)


# Minimal RFC 8949 CBOR decoder for WebAuthn attestationObject & COSE keys
def cbor_decode(data: bytes) -> Any:
    val, _ = _cbor_read(data, 0)
    return val


def _cbor_uint(data: bytes, pos: int, add: int) -> Tuple[int, int]:
    if add < 24:
        return add, pos
    if add == 24:
        return data[pos], pos + 1
    if add == 25:
        return struct.unpack(">H", data[pos:pos + 2])[0], pos + 2
    if add == 26:
        return struct.unpack(">I", data[pos:pos + 4])[0], pos + 4
    if add == 27:
        return struct.unpack(">Q", data[pos:pos + 8])[0], pos + 8
    raise ValueError("Unsupported CBOR integer")


def _cbor_read(data: bytes, pos: int) -> Tuple[Any, int]:
    b = data[pos]
    pos += 1
    mt = b >> 5
    add = b & 0x1F
    if mt == 0:
        return _cbor_uint(data, pos, add)
    if mt == 1:
        v, pos = _cbor_uint(data, pos, add)
        return -1 - v, pos
    if mt == 2:
        ln, pos = _cbor_uint(data, pos, add)
        return data[pos:pos + ln], pos + ln
    if mt == 3:
        ln, pos = _cbor_uint(data, pos, add)
        return data[pos:pos + ln].decode("utf-8"), pos + ln
    if mt == 4:
        ln, pos = _cbor_uint(data, pos, add)
        out = []
        for _ in range(ln):
            v, pos = _cbor_read(data, pos)
            out.append(v)
        return out, pos
    if mt == 5:
        ln, pos = _cbor_uint(data, pos, add)
        out = {}
        for _ in range(ln):
            k, pos = _cbor_read(data, pos)
            v, pos = _cbor_read(data, pos)
            out[k] = v
        return out, pos
    if mt == 7:
        if add == 20:
            return False, pos
        if add == 21:
            return True, pos
        if add == 22:
            return None, pos
    raise ValueError(f"Unsupported CBOR major type {mt}")


def cose_to_pem(cose_key: dict) -> str:
    """Convert a COSE public key map to PEM format."""
    kty = cose_key.get(1)
    alg = cose_key.get(3)
    if kty == 2 and alg == -7:  # EC2 ES256 (P-256)
        x = int.from_bytes(cose_key[-2], "big")
        y = int.from_bytes(cose_key[-3], "big")
        pub = ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()
    elif kty == 1 and alg == -8:  # OKP EdDSA (Ed25519)
        pub = ed25519.Ed25519PublicKey.from_public_bytes(cose_key[-2])
    elif kty == 3 and alg == -257:  # RSA RS256
        n = int.from_bytes(cose_key[-1], "big")
        e = int.from_bytes(cose_key[-2], "big")
        pub = rsa.RSAPublicNumbers(e, n).public_key()
    else:
        raise ValueError(f"Unsupported COSE key type/alg: kty={kty}, alg={alg}")
    return pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")


def parse_auth_data(auth_data: bytes) -> dict:
    if len(auth_data) < 37:
        raise ValueError("authenticatorData too short")
    rp_id_hash = auth_data[:32]
    flags = auth_data[32]
    sign_count = struct.unpack(">I", auth_data[33:37])[0]
    res = {
        "rp_id_hash": rp_id_hash,
        "up": bool(flags & 0x01),
        "uv": bool(flags & 0x04),
        "at": bool(flags & 0x40),
        "sign_count": sign_count,
    }
    if res["at"]:
        pos = 37 + 16  # skip AAGUID
        cred_len = struct.unpack(">H", auth_data[pos:pos + 2])[0]
        pos += 2
        cred_id = auth_data[pos:pos + cred_len]
        pos += cred_len
        cose_key, _ = _cbor_read(auth_data, pos)
        res["cred_id"] = cred_id
        res["cose_key"] = cose_key
    return res


def verify_signature(public_key_pem: str, auth_data: bytes, client_data_bytes: bytes, signature: bytes) -> bool:
    pub = serialization.load_pem_public_key(public_key_pem.encode("ascii"))
    signed = auth_data + hashlib.sha256(client_data_bytes).digest()
    try:
        if isinstance(pub, ec.EllipticCurvePublicKey):
            pub.verify(signature, signed, ec.ECDSA(hashes.SHA256()))
        elif isinstance(pub, ed25519.Ed25519PublicKey):
            pub.verify(signature, signed)
        elif isinstance(pub, rsa.RSAPublicKey):
            pub.verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
        else:
            return False
        return True
    except Exception:
        return False


CHALLENGES: Dict[str, dict] = {}


def issue_challenge(kind: str, rp_id: str, uid: Optional[int] = None) -> str:
    ch = b64u(secrets.token_bytes(32))
    CHALLENGES[ch] = {"kind": kind, "rp_id": rp_id, "uid": uid, "exp": time.time() + 300}
    if len(CHALLENGES) > 500:
        t = time.time()
        for k, v in list(CHALLENGES.items()):
            if v["exp"] < t:
                CHALLENGES.pop(k, None)
    return ch


def consume_challenge(ch: str, kind: str) -> Optional[dict]:
    rec = CHALLENGES.pop(ch, None) if ch else None
    if not rec or rec["kind"] != kind or rec["exp"] < time.time():
        return None
    return rec


def check_client_data(client_data_bytes: bytes, expected_type: str, expected_challenge: str, expected_origin: str) -> dict:
    cd = json.loads(client_data_bytes.decode("utf-8"))
    if cd.get("type") != expected_type:
        raise ValueError("Invalid clientDataJSON type")
    if cd.get("challenge") != expected_challenge:
        raise ValueError("Challenge mismatch")
    if expected_origin and cd.get("origin") != expected_origin:
        raise ValueError(f"Origin mismatch: {cd.get('origin')} != {expected_origin}")
    return cd
