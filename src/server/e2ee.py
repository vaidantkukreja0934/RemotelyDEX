"""Authenticated End-to-End Encryption (E2EE) for RemotelyDEX relay transport.

Protocol:
  1. Host holds a persistent Ed25519 identity keypair (DATA_DIR/host_ed25519.key, 0600)
     and a persistent ECDSA P-256 fallback keypair (DATA_DIR/host_ecdsa_p256.key, 0600)
     for browsers lacking WebCrypto Ed25519.
  2. For each relayed session, both sides generate ephemeral ECDH P-256 keypairs.
  3. Host signs (host_eph_pub || client_eph_pub || nonce [|| client_id]) with
     its Ed25519 (and ECDSA P-256) identity key so a relay cannot MitM the key exchange.
  4. Both sides derive directional 256-bit AES-GCM keys via HKDF-SHA256:
       - "rdx-e2ee-h2c-v1" (host -> client)
       - "rdx-e2ee-c2h-v1" (client -> host)
  5. Both sides compute the 6-digit SAS locally from (shared || host_eph_pub || client_eph_pub || nonce).
  6. Every message is encrypted with AES-256-GCM using a monotonic 64-bit sequence
     number as AAD and part of the 96-bit nonce, preventing replay or reordering.
"""
import base64
import hashlib
import os
import secrets
import struct
import time
from typing import Tuple

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import HOST_ECDSA_KEY_PATH, HOST_KEY_PATH

E2EE_SESSION_TTL = 12 * 3600


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _unb64u(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode(s + pad)


def load_or_create_host_identity() -> ed25519.Ed25519PrivateKey:
    if HOST_KEY_PATH.exists():
        raw = HOST_KEY_PATH.read_bytes()
        os.chmod(HOST_KEY_PATH, 0o600)
        try:
            key = serialization.load_pem_private_key(raw, password=None)
        except Exception as ex:
            raise RuntimeError(f"Host Ed25519 identity key is corrupted: {ex}") from ex
        if not isinstance(key, ed25519.Ed25519PrivateKey):
            raise RuntimeError("Host Ed25519 identity key has wrong key type")
        return key
    priv = ed25519.Ed25519PrivateKey.generate()
    pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    fd = os.open(HOST_KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, pem)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(HOST_KEY_PATH, 0o600)
    return priv


def load_or_create_host_ecdsa_identity() -> ec.EllipticCurvePrivateKey:
    if HOST_ECDSA_KEY_PATH.exists():
        raw = HOST_ECDSA_KEY_PATH.read_bytes()
        os.chmod(HOST_ECDSA_KEY_PATH, 0o600)
        try:
            key = serialization.load_pem_private_key(raw, password=None)
        except Exception as ex:
            raise RuntimeError(f"Host ECDSA identity key is corrupted: {ex}") from ex
        if not isinstance(key, ec.EllipticCurvePrivateKey):
            raise RuntimeError("Host ECDSA identity key has wrong key type")
        return key
    priv = ec.generate_private_key(ec.SECP256R1())
    pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    fd = os.open(HOST_ECDSA_KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, pem)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(HOST_ECDSA_KEY_PATH, 0o600)
    return priv


def host_fingerprint() -> str:
    priv = load_or_create_host_identity()
    pub_bytes = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    digest = hashlib.sha256(pub_bytes).hexdigest().upper()
    return ":".join(digest[i:i + 4] for i in range(0, 32, 4))


def host_public_key_b64u() -> str:
    priv = load_or_create_host_identity()
    return _b64u(priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    ))


def host_ecdsa_public_key_b64u() -> str:
    priv = load_or_create_host_ecdsa_identity()
    return _b64u(priv.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    ))


def host_ecdsa_fingerprint() -> str:
    priv = load_or_create_host_ecdsa_identity()
    pub_bytes = priv.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    digest = hashlib.sha256(pub_bytes).hexdigest().upper()
    return ":".join(digest[i:i + 4] for i in range(0, 32, 4))


class E2EESession:
    """Host-side E2EE session state using ECDH P-256 + HKDF-SHA256 + AES-256-GCM."""

    def __init__(self, ttl: int = E2EE_SESSION_TTL):
        self.id_priv = load_or_create_host_identity()
        self.ecdsa_priv = load_or_create_host_ecdsa_identity()
        self.eph_priv = ec.generate_private_key(ec.SECP256R1())
        self.eph_pub_raw = self.eph_priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        )
        self.nonce = secrets.token_bytes(16)
        self.h2c_key: bytes = b""
        self.c2h_key: bytes = b""
        self.tx_seq = 0
        self.rx_seq = -1
        self.established = False
        self.sas_code = ""
        self.created_at = time.time()
        self.expires_at = self.created_at + ttl
        self.authenticated_uid = None

    def is_expired(self) -> bool:
        return time.time() >= self.expires_at

    def handshake(self, client_eph_pub_b64u: str, client_id: str = "") -> dict:
        client_pub_raw = _unb64u(client_eph_pub_b64u)
        client_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), client_pub_raw)
        shared = self.eph_priv.exchange(ec.ECDH(), client_pub)

        salt = hashlib.sha256(self.nonce + client_pub_raw + self.eph_pub_raw).digest()
        self.h2c_key = HKDF(
            algorithm=hashes.SHA256(), length=32, salt=salt, info=b"rdx-e2ee-h2c-v1"
        ).derive(shared)
        self.c2h_key = HKDF(
            algorithm=hashes.SHA256(), length=32, salt=salt, info=b"rdx-e2ee-c2h-v1"
        ).derive(shared)

        transcript = self.eph_pub_raw + client_pub_raw + self.nonce
        if client_id:
            transcript += client_id.encode("utf-8")
        sig = self.id_priv.sign(transcript)

        ecdsa_pub_raw = self.ecdsa_priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        )
        ecdsa_bind_sig = self.id_priv.sign(b"rdx-ecdsa-bind-v1|" + ecdsa_pub_raw)
        der_sig = self.ecdsa_priv.sign(transcript, ec.ECDSA(hashes.SHA256()))
        r_val, s_val = decode_dss_signature(der_sig)
        raw_ecdsa_sig = r_val.to_bytes(32, "big") + s_val.to_bytes(32, "big")

        sas_hash = hashlib.sha256(shared + self.eph_pub_raw + client_pub_raw + self.nonce).digest()
        sas_num = struct.unpack(">I", sas_hash[:4])[0] % 1_000_000
        self.sas_code = f"{sas_num:06d}"
        self.established = True

        return {
            "host_eph_pub": _b64u(self.eph_pub_raw),
            "host_id_pub": host_public_key_b64u(),
            "host_ecdsa_pub": _b64u(ecdsa_pub_raw),
            "ecdsa_bind_sig": _b64u(ecdsa_bind_sig),
            "nonce": _b64u(self.nonce),
            "sig": _b64u(sig),
            "sig_ecdsa": _b64u(raw_ecdsa_sig),
            "sas": self.sas_code,
        }

    def encrypt(self, plaintext: bytes) -> Tuple[int, bytes, bytes]:
        if not self.established:
            raise RuntimeError("E2EE session not established")
        if self.is_expired():
            raise RuntimeError("E2EE session expired")
        seq = self.tx_seq
        self.tx_seq += 1
        iv = struct.pack(">Q", seq) + os.urandom(4)
        aad = struct.pack(">Q", seq)
        ct = AESGCM(self.h2c_key).encrypt(iv, plaintext, aad)
        return seq, iv, ct

    def decrypt(self, seq: int, iv: bytes, ciphertext: bytes) -> bytes:
        if not self.established:
            raise RuntimeError("E2EE session not established")
        if self.is_expired():
            raise ValueError("E2EE session expired")
        if seq <= self.rx_seq:
            raise ValueError("E2EE replay or out-of-order frame detected")
        if len(iv) != 12 or iv[:8] != struct.pack(">Q", seq):
            raise ValueError("E2EE nonce mismatch")
        aad = struct.pack(">Q", seq)
        pt = AESGCM(self.c2h_key).decrypt(iv, ciphertext, aad)
        self.rx_seq = seq
        return pt
