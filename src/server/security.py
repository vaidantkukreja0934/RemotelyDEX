"""Security primitives: password hashing, setup secret, rate limiting, TOTP MFA, tokens, origin checks."""
import asyncio
import base64
import hashlib
import hmac
import os
import re
import secrets
import struct
import sys
import time
from typing import Optional
from urllib.parse import quote

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Request

from .config import ALLOWED_HOSTS, SECRET_FILE, TOTP_ENC_KEY_PATH, TRUSTED_PROXIES
from .db import q


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _unb64u(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode(s + pad)


def hash_pw(p: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(p.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, dklen=32, maxmem=64*1024*1024)
    return "s2$%s$%s" % (b64(salt), b64(dk))


def check_pw(p: str, stored: str) -> bool:
    try:
        ver, s, h = stored.split("$")
        n = 2**15 if ver == "s2" else 2**14 if ver == "s1" else 0
        if not n:
            return False
        got = hashlib.scrypt(p.encode("utf-8"), salt=base64.b64decode(s), n=n, r=8, p=1, dklen=32, maxmem=64*1024*1024)
        return hmac.compare_digest(got, base64.b64decode(h))
    except Exception:
        return False


def tokhash(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


DUMMY_PW = hash_pw(secrets.token_hex(16))

_PW_SEM = None


def _pw_sem() -> asyncio.Semaphore:
    global _PW_SEM
    if _PW_SEM is None:
        _PW_SEM = asyncio.Semaphore(4)
    return _PW_SEM


async def ahash_pw(p: str) -> str:
    async with _pw_sem():
        return await asyncio.to_thread(hash_pw, p)


async def acheck_pw(p: str, stored: str) -> bool:
    async with _pw_sem():
        return await asyncio.to_thread(check_pw, p, stored)


# ---------------------------------------------------------------- setup secret
def ensure_setup_secret():
    """Create the one-time setup secret with owner-only permissions, atomically."""
    if q("SELECT COUNT(*) c FROM users").fetchone()["c"]:
        return None
    try:
        os.chmod(SECRET_FILE, 0o600)
        if SECRET_FILE.stat().st_size:
            return SECRET_FILE
    except OSError:
        pass
    tmp = SECRET_FILE.parent / (".setup-secret.%d" % os.getpid())
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, (secrets.token_urlsafe(32) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    try:
        os.link(tmp, SECRET_FILE)
    except FileExistsError:
        pass
    finally:
        tmp.unlink(missing_ok=True)
    os.chmod(SECRET_FILE, 0o600)
    return SECRET_FILE


def show_setup_secret() -> int:
    if q("SELECT COUNT(*) c FROM users").fetchone()["c"]:
        print("RemotelyDEX already has an account; no setup secret is needed.", file=sys.stderr)
        return 1
    f = ensure_setup_secret()
    if not f:
        print("No setup secret is available.", file=sys.stderr)
        return 1
    print(f.read_text().strip())
    return 0


# ---------------------------------------------------------------- IP / UA / Origin
def client_ip(req: Request) -> str:
    peer = req.client.host if req.client else "?"
    xf = req.headers.get("x-forwarded-for", "")
    if xf and peer in TRUSTED_PROXIES:
        parts = [p.strip() for p in xf.split(",") if p.strip()]
        for addr in reversed(parts):
            if addr not in TRUSTED_PROXIES:
                return addr
        if parts:
            return parts[0]
    return peer


def ua_label(ua: str) -> str:
    ua = ua or ""
    dev = (
        "iPhone" if "iPhone" in ua else
        "iPad" if "iPad" in ua else
        "Android" if "Android" in ua else
        "Mac" if "Macintosh" in ua else
        "Windows" if "Windows" in ua else
        "Linux" if "Linux" in ua else
        "Device"
    )
    br = (
        "Edge" if "Edg/" in ua else
        "Chrome" if ("Chrome/" in ua or "CriOS" in ua) else
        "Firefox" if "Firefox" in ua else
        "Safari" if "Safari" in ua else
        "Browser"
    )
    return "%s · %s" % (dev, br)


def is_https(req: Request) -> bool:
    if req.url.scheme == "https":
        return True
    peer = req.client.host if req.client else ""
    if peer in TRUSTED_PROXIES and req.headers.get("x-forwarded-proto", "").lower() == "https":
        return True
    return False


def _dynamic_allowed_hosts() -> set:
    hosts = set(ALLOWED_HOSTS)
    try:
        row = q("SELECT enabled, custom_domain, ddns_domain, relay_url FROM public_access WHERE id=1").fetchone()
        if row and row["enabled"]:
            for val in (row["custom_domain"], row["ddns_domain"]):
                if val:
                    hosts.add(val.strip().lower())
            if row["relay_url"]:
                h = re.sub(r"^https?://", "", row["relay_url"]).split("/")[0].lower()
                if h:
                    hosts.add(h)
    except Exception:
        pass
    return hosts


def same_origin(req: Request) -> bool:
    o = req.headers.get("origin")
    if not o:
        return True
    oh = re.sub(r"^https?://", "", o).split("/")[0].lower()
    host = req.headers.get("host", "").lower()
    xfh = req.headers.get("x-forwarded-host", "").lower()
    if oh and oh in (host, xfh):
        return True
    return oh in _dynamic_allowed_hosts()


# ---------------------------------------------------------------- rate limiting
FAILS = {}
BURST = {}


def _rl_get(key: str):
    f = FAILS.get(key)
    if f is not None:
        return f
    try:
        r = q("SELECT fails, t0, until FROM rate_limits WHERE key=?", key).fetchone()
        if r:
            f = (int(r["fails"]), float(r["t0"]), float(r["until"]))
            FAILS[key] = f
            return f
    except Exception:
        pass
    return None


def _rl_set(key: str, n: int, t0: float, until: float) -> None:
    FAILS[key] = (n, t0, until)
    try:
        q(
            "INSERT INTO rate_limits(key, fails, t0, until) VALUES(?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET fails=excluded.fails, t0=excluded.t0, until=excluded.until",
            key, n, t0, until,
        )
    except Exception:
        pass


def _rl_del(key: str) -> None:
    FAILS.pop(key, None)
    try:
        q("DELETE FROM rate_limits WHERE key=?", key)
    except Exception:
        pass


def throttled(key: str) -> int:
    f = _rl_get(key)
    if not f:
        return 0
    n, t0, until = f
    if until > time.time():
        return int(until - time.time())
    if time.time() - t0 > 900:
        _rl_del(key)
        return 0
    return 0


def fail(key: str) -> None:
    cur = _rl_get(key)
    n, t0, _ = cur if cur else (0, time.time(), 0)
    if time.time() - t0 > 900:
        n, t0 = 0, time.time()
    n = min(n + 1, 20)
    until = time.time() + (min(1800, 30 * 2 ** (n - 4)) if n >= 4 else 0)
    _rl_set(key, n, t0, until)
    if len(FAILS) > 5000:
        cutoff = time.time()
        for k, v in list(FAILS.items()):
            if v[2] < cutoff:
                _rl_del(k)


def burst_wait(key: str) -> int:
    lst = BURST.setdefault(key, [])
    cutoff = time.time() - 60
    while lst and lst[0] <= cutoff:
        lst.pop(0)
    if len(lst) >= 12:
        return max(1, int(lst[0] + 60 - time.time()))
    lst.append(time.time())
    return 0


def clear_rate_limit(key: str) -> None:
    _rl_del(key)
    BURST.pop(key, None)


def check_rate_keys(*keys: str) -> int:
    """Return max wait seconds across multiple rate-limit keys (IP + username + host)."""
    max_w = 0
    for k in keys:
        if not k:
            continue
        w = throttled(k) or burst_wait(k)
        if w > max_w:
            max_w = w
    return max_w


def record_fail(*keys: str) -> None:
    for k in keys:
        if k:
            fail(k)


def clear_rate_keys(*keys: str) -> None:
    for k in keys:
        if k:
            clear_rate_limit(k)


# ---------------------------------------------------------------- TOTP (RFC 6238) + encryption at rest
def _load_totp_key(create: bool = False) -> bytes:
    if TOTP_ENC_KEY_PATH.exists():
        raw = TOTP_ENC_KEY_PATH.read_bytes()
        if len(raw) != 32:
            raise RuntimeError("TOTP encryption key is corrupted; refusing to overwrite")
        os.chmod(TOTP_ENC_KEY_PATH, 0o600)
        return raw
    if not create:
        raise RuntimeError("TOTP encryption key is missing; cannot decrypt existing secret")
    key = os.urandom(32)
    fd = os.open(TOTP_ENC_KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, key)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(TOTP_ENC_KEY_PATH, 0o600)
    return key


def encrypt_totp_secret(secret: str) -> str:
    if not secret:
        return ""
    key = _load_totp_key(create=True)
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, secret.encode("utf-8"), b"rdx-totp-v1")
    return "enc:v1:" + _b64u(nonce + ct)


def decrypt_totp_secret(stored: Optional[str]) -> str:
    if not stored:
        return ""
    if not stored.startswith("enc:v1:"):
        return stored
    raw = _unb64u(stored[len("enc:v1:"):])
    nonce, ct = raw[:12], raw[12:]
    key = _load_totp_key(create=False)
    return AESGCM(key).decrypt(nonce, ct, b"rdx-totp-v1").decode("utf-8")


def migrate_plaintext_totp_secrets() -> int:
    migrated = 0
    rows = q("SELECT id, totp_secret FROM users WHERE totp_secret IS NOT NULL AND totp_secret <> ''").fetchall()
    for r in rows:
        sec = r["totp_secret"]
        if sec and not sec.startswith("enc:v1:"):
            q("UPDATE users SET totp_secret=? WHERE id=?", encrypt_totp_secret(sec), r["id"])
            migrated += 1
    return migrated


def generate_totp_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")


def totp_uri(secret: str, username: str, issuer: str = "RemotelyDEX") -> str:
    label = quote(f"{issuer}:{username}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def _totp_at(secret: str, counter: int) -> str:
    pad = "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(secret.upper() + pad, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code:06d}"


def verify_totp(secret: str, code: str, last_step: int = 0) -> Optional[int]:
    """Verify a 6-digit TOTP code with ±1 window drift and replay prevention."""
    plain = decrypt_totp_secret(secret)
    if not plain:
        return None
    code = re.sub(r"\s+", "", str(code or ""))
    if not re.fullmatch(r"\d{6}", code):
        return None
    step = int(time.time() // 30)
    for delta in (-1, 0, 1):
        cand_step = step + delta
        if cand_step <= last_step:
            continue
        if hmac.compare_digest(_totp_at(plain, cand_step), code):
            return cand_step
    return None


def generate_backup_codes(count: int = 8):
    codes = []
    for _ in range(count):
        raw = secrets.token_hex(6).upper()
        codes.append(f"{raw[:4]}-{raw[4:8]}-{raw[8:]}")
    return codes


# ---------------------------------------------------------------- ephemeral tokens
POWER_TOKENS = {}
POWER_TTL = 120


def issue_power_token(uid: int, action: str) -> str:
    tok = secrets.token_urlsafe(24)
    POWER_TOKENS[tok] = {"uid": uid, "action": action, "exp": time.time() + POWER_TTL}
    if len(POWER_TOKENS) > 200:
        t = time.time()
        for k, v in list(POWER_TOKENS.items()):
            if v["exp"] < t:
                POWER_TOKENS.pop(k, None)
    return tok


def take_power_token(uid: int, action: str, tok: str) -> bool:
    t = POWER_TOKENS.pop(tok, None) if tok else None
    if not t:
        return False
    return t["exp"] >= time.time() and t["uid"] == uid and t["action"] == action


import threading

WS_TICKETS = {}
_WS_TICKET_LOCK = threading.Lock()


def issue_ws_ticket(uid: int, scope: str, session_id: str = "", host: str = "") -> str:
    tok = secrets.token_urlsafe(32)
    t_now = time.time()
    norm_host = (host or "").strip().lower()
    with _WS_TICKET_LOCK:
        if len(WS_TICKETS) >= 300:
            for k, v in list(WS_TICKETS.items()):
                if v["exp"] < t_now:
                    WS_TICKETS.pop(k, None)
            if len(WS_TICKETS) >= 300:
                oldest = sorted(WS_TICKETS.items(), key=lambda kv: kv[1]["exp"])[:len(WS_TICKETS) - 200]
                for k, _ in oldest:
                    WS_TICKETS.pop(k, None)
        WS_TICKETS[tok] = {
            "uid": int(uid),
            "scope": str(scope),
            "session_id": str(session_id or ""),
            "host": norm_host,
            "exp": t_now + 30.0,
        }
    return tok


def consume_ws_ticket(tok: str, uid: int, scope: str, session_id: str = "", host: str = "") -> bool:
    if not tok or not isinstance(tok, str):
        return False
    norm_host = (host or "").strip().lower()
    with _WS_TICKET_LOCK:
        t = WS_TICKETS.pop(tok, None)
    if not t:
        return False
    if t["exp"] < time.time():
        return False
    if t["uid"] != int(uid):
        return False
    if t["scope"] != str(scope) and t["scope"] != "any":
        return False
    if t["session_id"] and session_id and t["session_id"] != str(session_id):
        return False
    if t["session_id"] and not session_id:
        return False
    if t["host"] and norm_host and t["host"] != norm_host:
        return False
    if t["host"] and not norm_host:
        return False
    return True


def revoke_ws_tickets(uid: int = None, session_id: str = None) -> None:
    with _WS_TICKET_LOCK:
        for k, v in list(WS_TICKETS.items()):
            if session_id is not None and v.get("session_id") == str(session_id):
                WS_TICKETS.pop(k, None)
            elif uid is not None and v.get("uid") == int(uid):
                WS_TICKETS.pop(k, None)
