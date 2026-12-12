"""RemotelyDEX FastAPI application: auth, MFA, WebAuthn, E2EE, monitoring, desktop, terminal, public access."""
import asyncio
import hashlib
import hmac
import json
import mimetypes
import os
from pathlib import Path
import platform as py_platform
import re
import secrets
import shutil
import socket
import sqlite3
import sys
import csv
import io
import subprocess
import time
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
import uvicorn

from . import webauthn as wa
from .config import (
    ALERT_WEBHOOK,
    ALLOWED_HOSTS,
    BASE,
    DATA_DIR,
    DRY_POWER,
    HOST,
    MAIN_DISPLAY,
    NTFY_URL,
    PORT,
    RP_ID,
    RP_ORIGIN,
    SESSION_DAYS,
    TRUSTED_PROXIES,
    VERSION,
    WEB_DIR,
    XAUTH,
)
from .db import event, get_db, log_login, now, q
from .desktop import CURSOR_MODES, DESK, QUALITY_PROFILES, RfbClientFilter, list_monitors, webrtc_available, x_available
from .e2ee import host_ecdsa_fingerprint, host_fingerprint
from .relay_client import RELAY_TUNNEL
from .os_adapters import IS_LINUX, PLATFORM_NAME, get_adapter
from .monitor import SAMP, audio_state, cpu_model, disks, invalidate_audio_cache, local_ip, meminfo, osrel, run_quiet, sampler_task, service_visibility, system_host_metrics, temp, vpn_status
from .public_access import diagnose_network, get_public_access_state, update_ddns_record, update_public_access_config
from .security import (
    DUMMY_PW,
    acheck_pw,
    ahash_pw,
    burst_wait,
    check_pw,
    check_rate_keys,
    clear_rate_keys,
    clear_rate_limit,
    client_ip,
    consume_ws_ticket,
    encrypt_totp_secret,
    ensure_setup_secret,
    fail,
    generate_backup_codes,
    generate_totp_secret,
    hash_pw,
    is_https,
    issue_power_token,
    issue_ws_ticket,
    migrate_plaintext_totp_secrets,
    record_fail,
    revoke_ws_tickets,
    same_origin,
    take_power_token,
    throttled,
    tokhash,
    totp_uri,
    ua_label,
    verify_totp,
)
from .terminal import TCOUNT, TERMS, Term, TermClient, next_term_name

_sampler_task: Optional[asyncio.Task] = None
_mfa_pending = {}


def _prune_mfa_pending() -> None:
    t = time.time()
    for k in [k for k, v in _mfa_pending.items() if v.get("exp", 0) < t]:
        _mfa_pending.pop(k, None)
    if len(_mfa_pending) > 500:
        for k in sorted(_mfa_pending, key=lambda x: _mfa_pending[x].get("exp", 0))[: len(_mfa_pending) - 500]:
            _mfa_pending.pop(k, None)
_startup_checks = {"ok": True, "warnings": []}


def _run_startup_self_test() -> dict:
    warnings = []
    ds = get_adapter().desktop_session_info()
    if not ds.get("capture_supported"):
        warnings.append(ds.get("guidance") or "Desktop capture unavailable")
    try:
        du = shutil.disk_usage(DATA_DIR)
        if du.free < 200 * 1024 * 1024:
            warnings.append("Low disk space (<200 MB free)")
    except OSError:
        pass
    return {"ok": len(warnings) == 0, "warnings": warnings}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _sampler_task, _startup_checks
    get_db()
    try:
        migrate_plaintext_totp_secrets()
    except Exception as ex:
        print(f"TOTP migration warning: {ex}", file=sys.stderr)
    DESK.sync_settings_from_db()
    _startup_checks = _run_startup_self_test()
    _sampler_task = asyncio.ensure_future(sampler_task())
    await RELAY_TUNNEL.sync_from_db()
    try:
        yield
    finally:
        if _sampler_task:
            _sampler_task.cancel()
        for t in list(TERMS.values()):
            t.kill()
        await RELAY_TUNNEL.stop()
        await DESK.stop()


app = FastAPI(title="RemotelyDEX", version=VERSION, docs_url=None, redoc_url=None, lifespan=lifespan)


def js(data, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


def err(msg: str, status: int = 400, **kw) -> JSONResponse:
    return js(dict(error=msg, **kw), status=status)


def bounded_int(value, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


async def body(req: Request) -> dict:
    try:
        d = await req.json()
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def cur_session(cookies: dict):
    c = cookies.get("rdx")
    if not c:
        return None
    r = q(
        "SELECT s.*, u.username, u.display, u.avatar_ts, u.totp_enabled, u.id AS uid2 "
        "FROM sess s JOIN users u ON u.id=s.uid WHERE s.tok=? AND s.exp>?",
        tokhash(c),
        now(),
    ).fetchone()
    if r and now() - r["seen"] > 60:
        q("UPDATE sess SET seen=? WHERE id=?", now(), r["id"])
    return r


def new_session(req: Request, uid: int, remember: bool, trusted_id: Optional[str] = None):
    tok = secrets.token_urlsafe(32)
    sid = secrets.token_hex(4)
    ua = req.headers.get("user-agent", "")[:300]
    days = SESSION_DAYS if remember else 1
    q(
        "INSERT INTO sess(id, uid, tok, created, seen, exp, ip, ua, label, trusted_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
        sid, uid, tokhash(tok), now(), now(), now() + days * 86400, client_ip(req), ua, ua_label(ua), trusted_id,
    )
    return tok, days


def set_cookie(resp: Response, req: Request, tok: str, days: int) -> None:
    resp.set_cookie(
        "rdx", tok, max_age=days * 86400, httponly=True, samesite="strict", secure=is_https(req), path="/"
    )


def rotate_session(req: Request, s):
    q("UPDATE users SET session_epoch=COALESCE(session_epoch,1)+1 WHERE id=?", s["uid"])
    q("DELETE FROM sess WHERE uid=? AND id<>?", s["uid"], s["id"])
    rem = max(60, int((s["exp"] or (now() + 86400)) - now()))
    remember = rem > 86400
    tok, days = new_session(req, s["uid"], remember, s["trusted_id"])
    if not remember:
        q("UPDATE sess SET exp=? WHERE tok=?", now() + rem, tokhash(tok))
    q("DELETE FROM sess WHERE id=?", s["id"])
    revoke_ws_tickets(uid=s["uid"])
    return tok, days


def require_auth(req: Request):
    s = cur_session(req.cookies)
    if not s:
        return None, err("Not signed in", 401)
    return s, None


# ---------------------------------------------------------------- middleware
class _PayloadTooLarge(Exception):
    pass


_CSP_RELAY_CACHE = {"ts": 0.0, "sources": []}


def _max_body_limit(path: str) -> int:
    if path in ("/api/wallpaper", "/api/avatar"):
        return 6_500_000
    if path.startswith("/api/"):
        return 1_048_576
    return 8_388_608


@app.middleware("http")
async def security_middleware(req: Request, call_next):
    if req.method in ("POST", "PUT", "PATCH", "DELETE"):
        if req.headers.get("x-rdx") != "1" or not same_origin(req):
            return err("Forbidden", 403)
        limit = _max_body_limit(req.url.path)
        cl = req.headers.get("content-length")
        if cl:
            try:
                if int(cl) > limit:
                    return err("Payload too large", 413)
            except ValueError:
                return err("Invalid Content-Length", 400)
        orig_receive = req._receive
        total_bytes = 0

        async def _bounded_receive():
            nonlocal total_bytes
            msg = await orig_receive()
            if msg.get("type") == "http.request":
                chunk = msg.get("body", b"")
                total_bytes += len(chunk)
                if total_bytes > limit:
                    raise _PayloadTooLarge()
            return msg

        req._receive = _bounded_receive

    def _is_too_large(ex: BaseException) -> bool:
        if isinstance(ex, _PayloadTooLarge):
            return True
        if isinstance(ex, BaseExceptionGroup):
            return any(_is_too_large(sub) for sub in ex.exceptions)
        if ex.__cause__ and _is_too_large(ex.__cause__):
            return True
        return False

    try:
        resp = await call_next(req)
    except BaseException as ex:
        if _is_too_large(ex):
            return err("Payload too large", 413)
        raise
    h = resp.headers
    h["X-Content-Type-Options"] = "nosniff"
    h["Referrer-Policy"] = "no-referrer"
    h["X-Frame-Options"] = "DENY"
    h["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if is_https(req):
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    connect_sources = ["'self'"]
    req_host = (req.headers.get("host") or "").strip().lower()
    if req_host and re.fullmatch(r"[a-z0-9.:\[\]-]+", req_host):
        ws_scheme = "wss" if is_https(req) else "ws"
        connect_sources.append(f"{ws_scheme}://{req_host}")
    p_path = req.url.path
    is_static = p_path.startswith(("/assets/", "/vendor/", "/fonts/")) or p_path in ("/sw.js", "/manifest.webmanifest")
    if not is_static:
        t_csp = time.time()
        if t_csp - _CSP_RELAY_CACHE["ts"] > 30.0:
            srcs = []
            try:
                pa_r = q("SELECT enabled, relay_url FROM public_access WHERE id=1").fetchone()
                if pa_r and pa_r["relay_url"]:
                    ru = pa_r["relay_url"].strip().rstrip("/")
                    if ru.startswith(("http://", "https://")):
                        r_host = ru.split("://", 1)[1].split("/", 1)[0]
                        if r_host:
                            r_scheme = "https" if ru.startswith("https://") else "http"
                            r_ws = "wss" if ru.startswith("https://") else "ws"
                            srcs = [f"{r_scheme}://{r_host}", f"{r_ws}://{r_host}"]
            except Exception:
                pass
            _CSP_RELAY_CACHE["sources"] = srcs
            _CSP_RELAY_CACHE["ts"] = t_csp
        connect_sources.extend(_CSP_RELAY_CACHE["sources"])
    h.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
        f"img-src 'self' data: blob:; font-src 'self'; connect-src {' '.join(dict.fromkeys(connect_sources))}; "
        "worker-src 'self' blob:; object-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'",
    )
    return resp


def _notification_cfg() -> dict:
    try:
        r = q("SELECT notify_new_device, notify_failed_login, ntfy_url, alert_webhook FROM app_settings WHERE id=1").fetchone()
        if r:
            return {
                "notify_new_device": bool(r["notify_new_device"]),
                "notify_failed_login": bool(r["notify_failed_login"]),
                "ntfy_url": (r["ntfy_url"] or NTFY_URL or "").strip(),
                "alert_webhook": (r["alert_webhook"] or ALERT_WEBHOOK or "").strip(),
            }
    except Exception:
        pass
    return {"notify_new_device": True, "notify_failed_login": True, "ntfy_url": NTFY_URL, "alert_webhook": ALERT_WEBHOOK}


async def _send_alert(title: str, body_txt: str, kind: str = "general") -> None:
    cfg = _notification_cfg()
    if kind == "new_device" and not cfg["notify_new_device"]:
        return
    if kind == "failed_login" and not cfg["notify_failed_login"]:
        return
    if os.environ.get("RDX_OFFLINE_TEST") == "1":
        return
    if cfg["ntfy_url"]:
        try:
            r = urllib.request.Request(cfg["ntfy_url"], data=body_txt.encode("utf-8"), headers={"Title": title})
            await asyncio.to_thread(urllib.request.urlopen, r, timeout=4)
        except Exception:
            pass
    if cfg["alert_webhook"]:
        try:
            payload = json.dumps({"title": title, "message": body_txt, "ts": now()}).encode("utf-8")
            r = urllib.request.Request(cfg["alert_webhook"], data=payload, headers={"Content-Type": "application/json"})
            await asyncio.to_thread(urllib.request.urlopen, r, timeout=4)
        except Exception:
            pass


# ---------------------------------------------------------------- state / setup / login
@app.get("/api/health")
async def h_health():
    try:
        du = shutil.disk_usage(DATA_DIR)
        disk_free_gb = round(du.free / (1024 ** 3), 2)
    except OSError:
        disk_free_gb = 0.0
    return js({
        "ok": True,
        "version": VERSION,
        "platform": PLATFORM_NAME,
        "x11_found": x_available(),
        "x11vnc_found": bool(shutil.which("x11vnc")) if IS_LINUX else x_available(),
        "disk_free_gb": disk_free_gb,
        "relay_connected": RELAY_TUNNEL.status().get("connected", False),
        "self_test": _startup_checks,
    })


@app.get("/api/ping")
async def h_ping(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js({"ok": True, "ts": now(), "desktop": DESK.status()})


@app.get("/api/state")
async def h_state(req: Request):
    n = q("SELECT COUNT(*) c FROM users").fetchone()["c"]
    if n == 0:
        try:
            ensure_setup_secret()
        except OSError:
            pass
    s = cur_session(req.cookies)
    pa = q("SELECT enabled FROM public_access WHERE id=1").fetchone()
    out = {
        "setup": n == 0,
        "authed": bool(s),
        "base": BASE,
        "version": VERSION,
        "public_access_enabled": bool(pa["enabled"]) if pa else False,
        "vpn": vpn_status(),
        "webrtc_available": webrtc_available(),
    }
    if s:
        out["user"] = {
            "id": s["uid"],
            "username": s["username"],
            "display": s["display"],
            "avatar": s["avatar_ts"] or 0,
            "totp_enabled": bool(s["totp_enabled"]),
        }
        out["sid"] = s["id"]
    return js(out)


@app.post("/api/setup")
async def h_setup(req: Request):
    if q("SELECT COUNT(*) c FROM users").fetchone()["c"]:
        return err("Already set up", 403)
    ip = "setup:" + client_ip(req)
    w = throttled(ip) or burst_wait(ip)
    if w:
        return err("Too many attempts. Try again in %d s." % w, 429, wait=w)
    d = await body(req)
    supplied = str(d.get("setup_secret", "")).strip()
    try:
        expected = ensure_setup_secret().read_text().strip()
    except (OSError, AttributeError):
        return err("Setup is not available. Ask the administrator to run the installer again.", 503)
    if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
        fail(ip)
        await asyncio.sleep(0.2)
        return err("A valid setup code is required", 403)

    un = str(d.get("username", "")).strip().lower()
    dn = str(d.get("display", "")).strip()[:40] or un
    pw = str(d.get("password", ""))
    if not re.fullmatch(r"[a-z0-9._-]{3,32}", un):
        return err("Username: 3–32 letters, numbers, . _ -")
    if len(pw) < 8:
        return err("Password must be at least 8 characters")

    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        if q("SELECT COUNT(*) c FROM users").fetchone()["c"]:
            db.execute("ROLLBACK")
            return err("Already set up", 403)
        cur = q("INSERT INTO users(username, display, pw, created) VALUES(?,?,?,?)", un, dn, await ahash_pw(pw), now())
        db.execute("COMMIT")
    except sqlite3.IntegrityError:
        db.execute("ROLLBACK")
        return err("Already set up", 403)
    except Exception:
        try:
            db.execute("ROLLBACK")
        except Exception:
            pass
        raise

    clear_rate_limit(ip)
    from .config import SECRET_FILE
    try:
        SECRET_FILE.unlink()
    except OSError:
        pass
    td_id = secrets.token_hex(6)
    ua_s = req.headers.get("user-agent", "")[:300]
    q(
        "INSERT INTO trusted_devices(id, uid, name, ua, ip, created, last_seen, revoked, approved) VALUES(?,?,?,?,?,?,?,0,1)",
        td_id, cur.lastrowid, ua_label(ua_s), ua_s, client_ip(req), now(), now(),
    )
    tok, days = new_session(req, cur.lastrowid, True, trusted_id=td_id)
    event("account", "Administrator account created")
    log_login(un, client_ip(req), ua_label(req.headers.get("user-agent", "")), "setup", "success", "local")
    resp = js({"ok": True})
    set_cookie(resp, req, tok, days)
    return resp


async def _consume_backup_code(uid: int, code: str) -> bool:
    norm = re.sub(r"[^A-Za-z0-9]", "", code or "").upper()
    if len(norm) == 8:
        formatted = f"{norm[:4]}-{norm[4:]}"
    elif len(norm) == 12:
        formatted = f"{norm[:4]}-{norm[4:8]}-{norm[8:]}"
    else:
        return False
    rows = q("SELECT id, code_hash FROM backup_codes WHERE uid=? AND used=0", uid).fetchall()
    for r in rows:
        if await acheck_pw(formatted, r["code_hash"]):
            q("UPDATE backup_codes SET used=1 WHERE id=?", r["id"])
            return True
    return False


@app.post("/api/login")
async def h_login(req: Request):
    ip = client_ip(req)
    d = await body(req)
    un = str(d.get("username", "")).strip().lower()
    pw = str(d.get("password", ""))
    mfa_code = str(d.get("totp_code", "")).strip()
    mfa_ticket = str(d.get("mfa_ticket", "")).strip()
    rate_keys = (f"ip:{ip}", f"user:{un}" if un else "")
    w = check_rate_keys(*rate_keys)
    if w:
        return err("Too many attempts. Try again in %d s." % w, 429, wait=w)
    ua = req.headers.get("user-agent", "")
    lbl = ua_label(ua)
    peer = req.client.host if req.client else ""
    remote = peer not in ("127.0.0.1", "::1") or bool(req.headers.get("x-forwarded-for", ""))
    trusted_pub = peer in TRUSTED_PROXIES and req.headers.get("x-rdx-public") == "1"
    conn_type = "public" if trusted_pub else ("remote" if remote else "local")
    pa_row = q("SELECT enabled FROM public_access WHERE id=1").fetchone()
    public_on = bool(pa_row and pa_row["enabled"])

    # Step 2 of MFA login using pending ticket
    if mfa_ticket and mfa_code:
        _prune_mfa_pending()
        pend = _mfa_pending.get(mfa_ticket)
        if not pend or pend["exp"] < time.time():
            _mfa_pending.pop(mfa_ticket, None)
            return err("MFA challenge expired. Please sign in again.", 401)
        u = q("SELECT * FROM users WHERE id=?", pend["uid"]).fetchone()
        if not u:
            return err("Invalid user", 401)
        step = verify_totp(u["totp_secret"], mfa_code, u["totp_last_step"] or 0)
        method = "password+totp"
        if step is None:
            if await _consume_backup_code(u["id"], mfa_code):
                method = "password+backup_code"
            else:
                record_fail(f"ip:{ip}", f"user:{u['username']}")
                log_login(u["username"], ip, lbl, "password+totp", "failed", conn_type)
                await asyncio.sleep(0.3)
                return err("Invalid authenticator or recovery code", 401)
        else:
            q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
        _mfa_pending.pop(mfa_ticket, None)
        clear_rate_keys(f"ip:{ip}", f"user:{u['username']}")
        tid = None
        if d.get("trust_device"):
            tid = secrets.token_hex(8)
            td_approved = 0 if DESK.require_approval else 1
            q(
                "INSERT INTO trusted_devices(id, uid, name, ua, ip, created, last_seen, approved) VALUES(?,?,?,?,?,?,?,?)",
                tid, u["id"], lbl, ua[:300], ip, now(), now(), td_approved,
            )
        seen_before = q(
            "SELECT 1 FROM login_history WHERE username=? AND ip=? AND label=? AND outcome='success' LIMIT 1",
            u["username"], ip, lbl,
        ).fetchone()
        tok, days = new_session(req, u["id"], bool(pend["remember"]), tid)
        if not seen_before:
            event("security", f"New device login: {lbl} from {ip} ({conn_type})")
            await _send_alert("RemotelyDEX New Device Login", f"{u['username']} signed in from {lbl} ({ip})", kind="new_device")
        event("login", f"Signed in from {lbl} ({conn_type}, MFA)")
        log_login(u["username"], ip, lbl, method, "success", conn_type)
        resp = js({"ok": True})
        set_cookie(resp, req, tok, days)
        return resp

    u = q("SELECT * FROM users WHERE username=?", un).fetchone()
    ok = (await acheck_pw(pw, u["pw"])) if u else ((await acheck_pw(pw, DUMMY_PW)) and False)
    if not ok:
        record_fail(*rate_keys)
        log_login(un or "unknown", ip, lbl, "password", "failed", conn_type)
        await _send_alert("RemotelyDEX Failed Login", f"Failed login for {un or 'unknown'} from {ip}", kind="failed_login")
        await asyncio.sleep(0.35)
        return err("Wrong username or password", 401)

    if public_on and not u["totp_enabled"]:
        log_login(u["username"], ip, lbl, "password", "blocked_no_mfa", conn_type)
        return err("Enable Two-Factor Authentication (TOTP) or sign in with a Passkey while Public Access is enabled.", 403)

    if u["totp_enabled"]:
        if mfa_code:
            step = verify_totp(u["totp_secret"], mfa_code, u["totp_last_step"] or 0)
            method = "password+totp"
            if step is None:
                if await _consume_backup_code(u["id"], mfa_code):
                    method = "password+backup_code"
                else:
                    record_fail(*rate_keys)
                    log_login(u["username"], ip, lbl, "password+totp", "failed", conn_type)
                    await asyncio.sleep(0.3)
                    return err("Invalid authenticator or recovery code", 401)
            else:
                q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
        else:
            ticket = secrets.token_urlsafe(24)
            _prune_mfa_pending()
            _mfa_pending[ticket] = {"uid": u["id"], "remember": bool(d.get("remember", True)), "exp": time.time() + 180}
            return js({"ok": False, "mfa_required": True, "mfa_ticket": ticket})
    else:
        method = "password"

    clear_rate_keys(*rate_keys)
    tid = None
    if d.get("trust_device"):
        tid = secrets.token_hex(8)
        td_approved = 0 if DESK.require_approval else 1
        q(
            "INSERT INTO trusted_devices(id, uid, name, ua, ip, created, last_seen, approved) VALUES(?,?,?,?,?,?,?,?)",
            tid, u["id"], lbl, ua[:300], ip, now(), now(), td_approved,
        )
    seen_before = q(
        "SELECT 1 FROM login_history WHERE username=? AND ip=? AND label=? AND outcome='success' LIMIT 1",
        u["username"], ip, lbl,
    ).fetchone()
    tok, days = new_session(req, u["id"], bool(d.get("remember", True)), tid)
    if not seen_before:
        event("security", f"New device login: {lbl} from {ip} ({conn_type})")
        await _send_alert("RemotelyDEX New Device Login", f"{u['username']} signed in from {lbl} ({ip})", kind="new_device")
    event("login", f"Signed in from {lbl} ({conn_type})")
    log_login(u["username"], ip, lbl, method, "success", conn_type)
    resp = js({"ok": True})
    set_cookie(resp, req, tok, days)
    return resp


@app.post("/api/logout")
async def h_logout(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    q("DELETE FROM sess WHERE id=?", s["id"])
    revoke_ws_tickets(session_id=s["id"])
    resp = js({"ok": True})
    resp.delete_cookie("rdx", path="/")
    return resp


@app.get("/api/ws-ticket")
async def h_ws_ticket(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    scope = str(req.query_params.get("scope", "any"))[:32]
    host = req.headers.get("host", "")
    return js({"ticket": issue_ws_ticket(s["uid"], scope, session_id=s["id"], host=host)})


# ---------------------------------------------------------------- profile / sessions / trusted devices / history
@app.patch("/api/profile")
async def h_profile(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
    dn = str(d.get("display", u["display"])).strip()[:40] or u["display"]
    un = str(d.get("username", u["username"])).strip().lower()
    un_changed = un != u["username"]
    if un_changed:
        rk = f"prof_un:{s['uid']}"
        w = check_rate_keys(rk)
        if w:
            return err("Too many attempts. Try again in %d s." % w, 429, wait=w)
        if not await acheck_pw(str(d.get("password", "")), u["pw"]):
            record_fail(rk)
            return err("Enter your current password to change the username", 403)
        if u["totp_enabled"]:
            step = verify_totp(u["totp_secret"], str(d.get("totp_code", "")), u["totp_last_step"] or 0)
            if step is None:
                record_fail(rk)
                return err("Enter your 6-digit 2FA code to change the username", 403)
            q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
        if not re.fullmatch(r"[a-z0-9._-]{3,32}", un):
            return err("Username: 3–32 letters, numbers, . _ -")
        clear_rate_keys(rk)
    try:
        q("UPDATE users SET display=?, username=? WHERE id=?", dn, un, u["id"])
    except sqlite3.IntegrityError:
        return err("That username is taken")
    resp = js({"ok": True, "user": {"id": u["id"], "username": un, "display": dn, "avatar": u["avatar_ts"] or 0}})
    if un_changed:
        tok, days = rotate_session(req, s)
        await RELAY_TUNNEL.revoke_all("Username changed")
        event("security", f"Username changed to {un}")
        set_cookie(resp, req, tok, days)
    return resp


MAGIC = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"RIFF": "image/webp"}


async def _read_body_capped(req: Request, max_bytes: int) -> Optional[bytes]:
    buf = bytearray()
    async for chunk in req.stream():
        if not chunk:
            continue
        if len(buf) + len(chunk) > max_bytes:
            return None
        buf.extend(chunk)
    return bytes(buf)


def _atomic_write_private(target: Path, data: bytes) -> None:
    tmp = target.parent / f".{target.name}.tmp.{secrets.token_hex(4)}"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            view = memoryview(data)
            written = 0
            while written < len(data):
                written += os.write(fd, view[written:])
            os.fsync(fd)
        finally:
            os.close(fd)
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def _extract_multipart_file(raw: bytes, content_type: str) -> Optional[bytes]:
    m = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', content_type, re.IGNORECASE)
    if not m:
        return None
    boundary = (m.group(1) or m.group(2)).encode("latin-1", errors="ignore")
    delim = b"--" + boundary
    for part in raw.split(delim):
        if b"Content-Disposition" not in part:
            continue
        sep = part.find(b"\r\n\r\n")
        if sep < 0:
            continue
        hdr = part[:sep].decode("latin-1", errors="ignore").lower()
        if "filename=" in hdr or 'name="file"' in hdr or 'name="wallpaper"' in hdr:
            payload = part[sep + 4:]
            if payload.endswith(b"\r\n"):
                payload = payload[:-2]
            return payload
    return None


@app.put("/api/profile/avatar")
async def h_avatar_put(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    data = await _read_body_capped(req, 1_500_000)
    if data is None:
        return err("Image too large (max 1.5 MB)", 413)
    mime = next((m for k, m in MAGIC.items() if data.startswith(k)), None)
    if not mime or (mime == "image/webp" and data[8:12] != b"WEBP"):
        return err("Use a PNG, JPEG or WebP image")
    _atomic_write_private(DATA_DIR / f"avatar-{s['uid']}.bin", data)
    ts = int(time.time() * 1000)
    q("UPDATE users SET avatar_mime=?, avatar_ts=? WHERE id=?", mime, ts, s["uid"])
    return js({"ok": True, "avatar": ts})


@app.get("/api/profile/avatar")
async def h_avatar_get(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    u = q("SELECT avatar_mime FROM users WHERE id=?", s["uid"]).fetchone()
    f = DATA_DIR / f"avatar-{s['uid']}.bin"
    if not f.exists():
        f = DATA_DIR / "avatar"
    if not u["avatar_mime"] or not f.exists():
        return Response(status_code=404)
    return Response(content=f.read_bytes(), media_type=u["avatar_mime"], headers={"Cache-Control": "private, max-age=86400"})


@app.delete("/api/profile/avatar")
async def h_avatar_del(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    q("UPDATE users SET avatar_mime=NULL, avatar_ts=0 WHERE id=?", s["uid"])
    (DATA_DIR / f"avatar-{s['uid']}.bin").unlink(missing_ok=True)
    (DATA_DIR / "avatar").unlink(missing_ok=True)
    return js({"ok": True})


@app.post("/api/password")
async def h_password(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    key = "pw:" + str(s["uid"])
    w = throttled(key)
    if w:
        return err("Too many attempts. Try again in %d s." % w, 429, wait=w)
    d = await body(req)
    u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
    if not await acheck_pw(str(d.get("current", "")), u["pw"]):
        fail(key)
        await asyncio.sleep(0.35)
        return err("Current password is wrong", 403)
    new = str(d.get("new", ""))
    if len(new) < 8:
        return err("New password must be at least 8 characters")
    clear_rate_limit(key)
    q("UPDATE users SET pw=? WHERE id=?", await ahash_pw(new), u["id"])
    tok, days = rotate_session(req, s)
    await RELAY_TUNNEL.revoke_all("Password changed")
    event("security", "Password changed")
    resp = js({"ok": True})
    set_cookie(resp, req, tok, days)
    return resp


@app.get("/api/sessions")
async def h_sessions(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    rows = q("SELECT id, created, seen, ip, label FROM sess WHERE uid=? AND exp>? ORDER BY seen DESC", s["uid"], now()).fetchall()
    return js([dict(id=r["id"], created=r["created"], seen=r["seen"], ip=r["ip"], label=r["label"], current=r["id"] == s["id"]) for r in rows])


@app.delete("/api/sessions/{sid}")
async def h_sess_del(req: Request, sid: str):
    s, e = require_auth(req)
    if e:
        return e
    q("DELETE FROM sess WHERE id=? AND uid=? AND id<>?", sid, s["uid"], s["id"])
    return js({"ok": True})


@app.post("/api/sessions/revoke-others")
async def h_sess_others(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    tok, days = rotate_session(req, s)
    await RELAY_TUNNEL.revoke_all("Signed out other devices")
    event("security", "Signed out other devices")
    resp = js({"ok": True})
    set_cookie(resp, req, tok, days)
    return resp


@app.get("/api/trusted-devices")
async def h_trusted_list(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    rows = q("SELECT id, name, ip, created, last_seen, revoked FROM trusted_devices WHERE uid=? AND revoked=0 ORDER BY last_seen DESC", s["uid"]).fetchall()
    return js([dict(r) for r in rows])


@app.post("/api/trusted-devices")
async def h_trusted_add(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    if DESK.require_approval and not DESK.is_connection_approved(s["uid"], s["id"], s["trusted_id"]):
        return err("Approve this session from another trusted device before trusting this browser", 403)
    d = await body(req)
    ua = req.headers.get("user-agent", "")
    name = str(d.get("name") or ua_label(ua)).strip()[:60]
    tid = secrets.token_hex(8)
    q(
        "INSERT INTO trusted_devices(id, uid, name, ua, ip, created, last_seen) VALUES(?,?,?,?,?,?,?)",
        tid, s["uid"], name, ua[:300], client_ip(req), now(), now(),
    )
    q("UPDATE sess SET trusted_id=? WHERE id=?", tid, s["id"])
    event("security", f"Trusted device added: {name}")
    return js({"ok": True, "id": tid, "name": name})


@app.delete("/api/trusted-devices/{tid}")
async def h_trusted_del(req: Request, tid: str):
    s, e = require_auth(req)
    if e:
        return e
    q("UPDATE trusted_devices SET revoked=1 WHERE id=? AND uid=?", tid, s["uid"])
    q("DELETE FROM sess WHERE trusted_id=? AND uid=?", tid, s["uid"])
    event("security", "Trusted device revoked")
    return js({"ok": True})


@app.get("/api/login-history")
async def h_login_history(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    rows = q("SELECT ts, username, ip, label, method, outcome, conn_type FROM login_history ORDER BY id DESC LIMIT 30").fetchall()
    return js([dict(r) for r in rows])


# ---------------------------------------------------------------- MFA (TOTP) & WebAuthn
@app.get("/api/mfa/status")
async def h_mfa_status(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    u = q("SELECT totp_enabled FROM users WHERE id=?", s["uid"]).fetchone()
    rem = q("SELECT COUNT(*) c FROM backup_codes WHERE uid=? AND used=0", s["uid"]).fetchone()["c"]
    return js({"enabled": bool(u["totp_enabled"]), "backup_codes_remaining": rem})


@app.post("/api/mfa/setup")
async def h_mfa_setup(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
    if u["totp_enabled"]:
        rk = f"mfa_rep:{s['uid']}"
        w = check_rate_keys(rk)
        if w:
            return err("Too many attempts. Try again in %d s." % w, 429, wait=w)
        if not await acheck_pw(str(d.get("password", "")), u["pw"]):
            record_fail(rk)
            return err("Enter your current password to replace 2FA", 403)
        code = str(d.get("totp_code", "")).strip()
        step = verify_totp(u["totp_secret"], code, u["totp_last_step"] or 0) if code else None
        if step is None and not (code and await _consume_backup_code(u["id"], code)):
            record_fail(rk)
            return err("Enter your current 2FA or recovery code to replace 2FA", 403)
        if step is not None:
            q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
        clear_rate_keys(rk)
    secret = generate_totp_secret()
    q("UPDATE users SET totp_secret=? WHERE id=?", encrypt_totp_secret(secret), u["id"])
    return js({"secret": secret, "otpauth_uri": totp_uri(secret, u["username"])})


@app.post("/api/mfa/enable")
async def h_mfa_enable(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
    if not u["totp_secret"]:
        return err("Start MFA setup first")
    step = verify_totp(u["totp_secret"], str(d.get("code", "")), 0)
    if step is None:
        return err("Invalid 6-digit authenticator code", 400)
    codes = generate_backup_codes(8)
    q("DELETE FROM backup_codes WHERE uid=?", u["id"])
    for c in codes:
        q("INSERT INTO backup_codes(uid, code_hash, used, created) VALUES(?,?,0,?)", u["id"], await ahash_pw(c), now())
    q("UPDATE users SET totp_enabled=1, totp_last_step=? WHERE id=?", step, u["id"])
    tok, days = rotate_session(req, s)
    await RELAY_TUNNEL.revoke_all("Two-factor authentication updated")
    event("security", "Two-factor authentication (TOTP) enabled")
    resp = js({"ok": True, "backup_codes": codes})
    set_cookie(resp, req, tok, days)
    return resp


@app.post("/api/mfa/disable")
async def h_mfa_disable(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    rk = f"mfa_dis:{s['uid']}"
    w = check_rate_keys(rk)
    if w:
        return err("Too many attempts. Try again in %d s." % w, 429, wait=w)
    d = await body(req)
    u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
    if not await acheck_pw(str(d.get("password", "")), u["pw"]):
        record_fail(rk)
        return err("Current password is wrong", 403)
    if u["totp_enabled"]:
        code = str(d.get("totp_code", "")).strip()
        if not code:
            record_fail(rk)
            return err("Current 2FA or recovery code is required to disable 2FA", 403)
        step = verify_totp(u["totp_secret"], code, u["totp_last_step"] or 0)
        if step is None and not await _consume_backup_code(u["id"], code):
            record_fail(rk)
            return err("Invalid 2FA or recovery code", 403)
    clear_rate_keys(rk)
    q("UPDATE users SET totp_enabled=0, totp_secret=NULL, totp_last_step=0 WHERE id=?", u["id"])
    q("DELETE FROM backup_codes WHERE uid=?", u["id"])
    tok, days = rotate_session(req, s)
    await RELAY_TUNNEL.revoke_all("Two-factor authentication disabled")
    event("security", "Two-factor authentication disabled")
    resp = js({"ok": True})
    set_cookie(resp, req, tok, days)
    return resp


@app.get("/api/webauthn/credentials")
async def h_wa_list(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    rows = q("SELECT id, name, created, last_used FROM webauthn_creds WHERE uid=? ORDER BY created DESC", s["uid"]).fetchall()
    return js([dict(r) for r in rows])


def _trusted_webauthn_hosts() -> set:
    hosts = {"localhost", "127.0.0.1"}
    hosts.update(h.split(":")[0] for h in ALLOWED_HOSTS if h)
    try:
        row = q("SELECT custom_domain, ddns_domain FROM public_access WHERE id=1").fetchone()
        if row:
            for v in (row["custom_domain"], row["ddns_domain"]):
                if v:
                    hosts.add(re.sub(r"^https?://", "", v).split("/")[0].split(":")[0].lower())
    except Exception:
        pass
    return hosts


def _webauthn_rp_id(req: Request) -> Optional[str]:
    if RP_ID:
        return RP_ID
    host_only = req.headers.get("host", "").split(":")[0].strip().lower()
    if host_only in _trusted_webauthn_hosts():
        return host_only
    return None


def _origin_scheme_host(orig: str) -> tuple[str, str]:
    s, _, hp = orig.strip().rstrip("/").lower().partition("://")
    return s, (hp.split("/")[0].split(":")[0] if hp else "")


def _webauthn_expected_origin(req: Request, rp_id: str) -> str:
    req_orig = (req.headers.get("origin") or "").strip().rstrip("/")
    req_orig_l = req_orig.lower()
    req_scheme, req_host = _origin_scheme_host(req_orig_l)
    if RP_ORIGIN:
        allowed = [o.strip().rstrip("/").lower() for o in RP_ORIGIN.split(",") if o.strip()]
        allowed_sh = {_origin_scheme_host(o) for o in allowed}
        if req_orig_l and (req_orig_l in allowed or (req_host == rp_id and (req_scheme, req_host) in allowed_sh)):
            return req_orig_l
        return allowed[0]
    scheme = "https" if is_https(req) else "http"
    if req_orig_l and req_scheme == scheme and req_host == rp_id and rp_id in _trusted_webauthn_hosts():
        return req_orig_l
    host_hdr = req.headers.get("host", "").strip().lower()
    host_only = host_hdr.split(":")[0]
    if host_only == rp_id and host_only in _trusted_webauthn_hosts():
        return f"{scheme}://{host_hdr}"
    return f"{scheme}://{rp_id}"


@app.post("/api/webauthn/register/options")
async def h_wa_reg_opts(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    rp_id = _webauthn_rp_id(req)
    if not rp_id:
        return err("Configure RDX_RP_ID and RDX_RP_ORIGIN (or RDX_ALLOWED_HOSTS) for Passkey registration", 400)
    ch = wa.issue_challenge("register", rp_id, s["uid"])
    creds = q("SELECT id FROM webauthn_creds WHERE uid=?", s["uid"]).fetchall()
    return js({
        "challenge": ch,
        "rp": {"name": "RemotelyDEX", "id": rp_id},
        "user": {"id": wa.b64u(str(s["uid"]).encode()), "name": s["username"], "displayName": s["display"]},
        "pubKeyCredParams": [{"type": "public-key", "alg": -7}, {"type": "public-key", "alg": -8}, {"type": "public-key", "alg": -257}],
        "timeout": 60000,
        "authenticatorSelection": {"residentKey": "preferred", "userVerification": "preferred"},
        "excludeCredentials": [{"type": "public-key", "id": r["id"]} for r in creds],
    })


@app.post("/api/webauthn/register/verify")
async def h_wa_reg_verify(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    ch = str(d.get("challenge", ""))
    rec = wa.consume_challenge(ch, "register")
    if not rec or rec["uid"] != s["uid"]:
        return err("Registration challenge expired or invalid", 400)
    try:
        resp_obj = d.get("response") if isinstance(d.get("response"), dict) else {}
        cd_b64 = d.get("clientDataJSON") or resp_obj.get("clientDataJSON") or ""
        att_b64 = d.get("attestationObject") or resp_obj.get("attestationObject") or ""
        cd_bytes = wa.unb64u(cd_b64)
        origin = _webauthn_expected_origin(req, rec["rp_id"])
        wa.check_client_data(cd_bytes, "webauthn.create", ch, origin)
        att = wa.cbor_decode(wa.unb64u(att_b64))
        ad = wa.parse_auth_data(att["authData"])
        expected_rp_hash = hashlib.sha256(rec["rp_id"].encode("utf-8")).digest()
        if not hmac.compare_digest(ad["rp_id_hash"], expected_rp_hash):
            return err("RP ID hash mismatch", 400)
        if not ad["up"] or not ad["at"]:
            return err("User presence or attested credential missing", 400)
        cid = wa.b64u(ad["cred_id"])
        if q("SELECT 1 FROM webauthn_creds WHERE id=?", cid).fetchone():
            return err("Passkey already registered", 409)
        pem = wa.cose_to_pem(ad["cose_key"])
        name = str(d.get("name") or ua_label(req.headers.get("user-agent", ""))).strip()[:50]
        q(
            "INSERT INTO webauthn_creds(id, uid, name, public_key_pem, sign_count, created, last_used) VALUES(?,?,?,?,?,?,?)",
            cid, s["uid"], name, pem, ad["sign_count"], now(), now(),
        )
        event("security", f"Passkey registered: {name}")
        return js({"ok": True, "id": cid, "name": name})
    except Exception as ex:
        return err(f"Passkey verification failed: {ex}", 400)


@app.delete("/api/webauthn/credentials/{cid}")
async def h_wa_del(req: Request, cid: str):
    s, e = require_auth(req)
    if e:
        return e
    q("DELETE FROM webauthn_creds WHERE id=? AND uid=?", cid, s["uid"])
    event("security", "Passkey removed")
    return js({"ok": True})


@app.post("/api/webauthn/login/options")
async def h_wa_login_opts(req: Request):
    rp_id = _webauthn_rp_id(req)
    if not rp_id:
        return err("Configure RDX_RP_ID and RDX_RP_ORIGIN (or RDX_ALLOWED_HOSTS) for Passkey sign-in", 400)
    ch = wa.issue_challenge("login", rp_id)
    creds = q("SELECT id FROM webauthn_creds").fetchall()
    if not creds:
        return err("No passkeys registered on this host", 404)
    return js({
        "challenge": ch,
        "rpId": rp_id,
        "timeout": 60000,
        "userVerification": "preferred",
        "allowCredentials": [{"type": "public-key", "id": r["id"]} for r in creds],
    })


@app.post("/api/webauthn/login/verify")
async def h_wa_login_verify(req: Request):
    ip = client_ip(req)
    w = throttled(ip) or burst_wait(ip)
    if w:
        return err("Too many attempts. Try again in %d s." % w, 429, wait=w)
    d = await body(req)
    ch = str(d.get("challenge", ""))
    rec = wa.consume_challenge(ch, "login")
    if not rec:
        return err("Passkey challenge expired or invalid", 400)
    cid = str(d.get("id", ""))
    cred = q("SELECT c.*, u.username FROM webauthn_creds c JOIN users u ON u.id=c.uid WHERE c.id=?", cid).fetchone()
    if not cred:
        fail(ip)
        return err("Unknown passkey", 401)
    try:
        resp_obj = d.get("response") if isinstance(d.get("response"), dict) else {}
        cd_b64 = d.get("clientDataJSON") or resp_obj.get("clientDataJSON") or ""
        ad_b64 = d.get("authenticatorData") or resp_obj.get("authenticatorData") or ""
        sig_b64 = d.get("signature") or resp_obj.get("signature") or ""
        cd_bytes = wa.unb64u(cd_b64)
        ad_bytes = wa.unb64u(ad_b64)
        sig_bytes = wa.unb64u(sig_b64)
        wa.check_client_data(cd_bytes, "webauthn.get", ch, _webauthn_expected_origin(req, rec["rp_id"]))
        ad = wa.parse_auth_data(ad_bytes)
        if not hmac.compare_digest(ad["rp_id_hash"], hashlib.sha256(rec["rp_id"].encode("utf-8")).digest()):
            return err("RP ID mismatch", 400)
        if not ad["up"]:
            return err("User presence required", 400)
        if ad["sign_count"] and cred["sign_count"] and ad["sign_count"] <= cred["sign_count"]:
            return err("Passkey counter anomaly detected", 403)
        if not wa.verify_signature(cred["public_key_pem"], ad_bytes, cd_bytes, sig_bytes):
            fail(ip)
            log_login(cred["username"], ip, ua_label(req.headers.get("user-agent", "")), "passkey", "failed")
            return err("Passkey signature invalid", 401)
        q("UPDATE webauthn_creds SET sign_count=?, last_used=? WHERE id=?", ad["sign_count"], now(), cid)
        clear_rate_limit(ip)
        tok, days = new_session(req, cred["uid"], True)
        lbl = ua_label(req.headers.get("user-agent", ""))
        event("login", f"Signed in with Passkey from {lbl}")
        log_login(cred["username"], ip, lbl, "passkey", "success")
        resp = js({"ok": True})
        set_cookie(resp, req, tok, days)
        return resp
    except Exception as ex:
        fail(ip)
        return err(f"Passkey login failed: {ex}", 400)


# ---------------------------------------------------------------- prefs / wallpaper / events / system
@app.get("/api/prefs")
async def h_prefs_get(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js(json.loads(q("SELECT prefs FROM users WHERE id=?", s["uid"]).fetchone()["prefs"] or "{}"))


@app.put("/api/prefs")
async def h_prefs_put(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    raw = await req.body()
    if len(raw) > 16000:
        return err("Too large", 413)
    try:
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise ValueError
    except Exception:
        return err("Bad JSON")
    q("UPDATE users SET prefs=? WHERE id=?", json.dumps(obj, separators=(",", ":")), s["uid"])
    return js({"ok": True})


def _sniff_image_mime(data: bytes) -> Optional[str]:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


@app.put("/api/wallpaper")
async def h_wall_put(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    ct = req.headers.get("content-type") or ""
    is_mp = "multipart/form-data" in ct.lower()
    raw = await _read_body_capped(req, 6_200_000 if is_mp else 6_000_000)
    if raw is None:
        return err("Wallpaper must be under 6 MB", 413)
    if is_mp:
        data = _extract_multipart_file(raw, ct)
        if data is None:
            return err("Could not read uploaded wallpaper form data", 400)
    else:
        data = raw
    if not data:
        return err("No image data received", 400)
    if len(data) > 6_000_000:
        return err("Wallpaper must be under 6 MB", 413)
    mime = _sniff_image_mime(data)
    if not mime:
        return err("Unsupported image format. Upload a JPEG, PNG, or WebP under 6 MB", 415)
    target = DATA_DIR / f"wallpaper-{s['uid']}.bin"
    _atomic_write_private(target, data)
    ts = int(time.time() * 1000)
    return js({"ok": True, "v": ts, "ts": ts, "mime": mime})


@app.get("/api/wallpaper")
async def h_wall_get(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    f = DATA_DIR / f"wallpaper-{s['uid']}.bin"
    if not f.exists():
        f = DATA_DIR / "wallpaper.jpg"
    if not f.exists():
        return Response(status_code=404)
    raw = f.read_bytes()
    mime = _sniff_image_mime(raw) or "image/jpeg"
    return Response(content=raw, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})


@app.delete("/api/wallpaper")
async def h_wall_del(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    (DATA_DIR / f"wallpaper-{s['uid']}.bin").unlink(missing_ok=True)
    (DATA_DIR / "wallpaper.jpg").unlink(missing_ok=True)
    return js({"ok": True})


@app.get("/api/events")
async def h_events(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js([dict(ts=r["ts"], kind=r["kind"], msg=r["msg"]) for r in q("SELECT * FROM events ORDER BY id DESC LIMIT 20")])


@app.get("/api/system")
async def h_system(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    SAMP.mark_demand(monitoring_view=(req.query_params.get("view") == "mo"))
    hm, aud = await asyncio.gather(system_host_metrics(), audio_state())
    o = hm["os"]
    return js({
        "hostname": socket.gethostname(),
        "platform": PLATFORM_NAME,
        "os": o.get("PRETTY_NAME", PLATFORM_NAME.capitalize()).strip('"'),
        "kernel": py_platform.release(),
        "arch": py_platform.machine(),
        "uptime": hm["uptime"],
        "cpu_model": hm["cpu_model"],
        "cores": os.cpu_count() or 1,
        "load": hm["load"],
        "temp": hm["temp"],
        "mem": hm["mem"],
        "cpu": list(SAMP.cpu),
        "cpu_now": SAMP.cpu[-1] if SAMP.cpu else 0,
        "per_core": SAMP.cores,
        "memh": list(SAMP.mem),
        "rx": list(SAMP.rx),
        "tx": list(SAMP.tx),
        "rx_now": SAMP.rxr,
        "tx_now": SAMP.txr,
        "disks": hm["disks"],
        "ip": hm["ip"],
        "procs": SAMP.procs,
        "desktop": DESK.status(),
        "terminals": len([t for t in TERMS.values() if t.alive]),
        "x_ok": hm["x_ok"],
        "audio": aud,
        "vpn": hm["vpn"],
    })



_UPDATE_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_UPDATE_BRANCH_RE = re.compile(r"^[A-Za-z0-9_./-]+$")
_UPDATE_CACHE = {"ts": 0.0, "data": None}
_UPDATE_CACHE_TTL = 900.0
_UPDATE_LOCK = asyncio.Lock()


def _update_paths() -> tuple[Path, Path, Path]:
    return (
        DATA_DIR / "update-status.json",
        DATA_DIR / "update.log",
        DATA_DIR / "run-update.sh",
    )


def _update_repo_branch() -> tuple[str, str]:
    repo = os.environ.get("RDX_REPO", "vaidantkukreja0934/RemotelyDEX").strip()
    branch = os.environ.get("RDX_BRANCH", "main").strip()
    if not _UPDATE_REPO_RE.fullmatch(repo):
        repo = "vaidantkukreja0934/RemotelyDEX"
    if not _UPDATE_BRANCH_RE.fullmatch(branch):
        branch = "main"
    return repo, branch


def _parse_semver(v: str) -> tuple[int, ...]:
    s = str(v or "").strip().lstrip("vV")
    core = re.split(r"[-+]", s, maxsplit=1)[0]
    parts = [int(x) for x in re.findall(r"\d+", core)[:4]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _is_newer_version(latest: str, current: str) -> bool:
    if not latest or not current:
        return False
    return _parse_semver(latest) > _parse_semver(current)


def _fetch_github_latest(repo: str, branch: str) -> dict:
    headers = {
        "User-Agent": f"RemotelyDEX/{VERSION}",
        "Accept": "application/vnd.github+json",
    }
    rel_url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        req = urllib.request.Request(rel_url, headers=headers)
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        tag = str(data.get("tag_name") or "").strip()
        latest = tag.lstrip("vV")
        if latest:
            return {
                "latest_version": latest,
                "release_url": str(data.get("html_url") or f"https://github.com/{repo}/releases"),
                "release_notes": str(data.get("body") or "")[:1200],
                "published_at": str(data.get("published_at") or ""),
                "source": "github_release",
            }
    except Exception:
        pass

    raw_url = f"https://raw.githubusercontent.com/{repo}/{branch}/src/server/config.py"
    req = urllib.request.Request(raw_url, headers={"User-Agent": f"RemotelyDEX/{VERSION}"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        cfg_txt = resp.read().decode("utf-8", "replace")
    m = re.search(r'VERSION\s*=\s*["\']([^"\']+)["\']', cfg_txt)
    if not m:
        raise ValueError("Could not parse remote VERSION")
    return {
        "latest_version": m.group(1).strip().lstrip("vV"),
        "release_url": f"https://github.com/{repo}",
        "release_notes": "",
        "published_at": "",
        "source": "github_main",
    }


def _read_update_status() -> dict:
    status_file, log_file, _ = _update_paths()
    out = {
        "state": "idle",
        "from_version": VERSION,
        "target_version": "",
        "started_at": 0,
        "finished_at": 0,
        "exit_code": None,
        "error": None,
        "log_tail": "",
    }
    if status_file.exists():
        try:
            loaded = json.loads(status_file.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                out.update(loaded)
        except Exception:
            pass
    if out.get("state") == "running" and out.get("started_at"):
        if (time.time() - float(out["started_at"])) > 600:
            out["state"] = "failed"
            out["error"] = out.get("error") or "Update timed out"
            try:
                status_file.write_text(json.dumps(out), encoding="utf-8")
            except OSError:
                pass
    if log_file.exists():
        try:
            lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
            out["log_tail"] = "\n".join(lines[-25:])
        except Exception:
            pass
    return out


def _write_update_status(data: dict) -> None:
    status_file, _, _ = _update_paths()
    tmp = status_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(status_file)


def _launch_self_update(repo: str, branch: str, target_version: str = "") -> dict:
    if PLATFORM_NAME == "windows" or os.name == "nt":
        raise RuntimeError("In-app update on Windows is not supported yet; run dist\\remotelydex-upgrade.ps1 in PowerShell.")

    status_file, log_file, runner_file = _update_paths()
    started = int(time.time())
    st = {
        "state": "running",
        "from_version": VERSION,
        "target_version": target_version,
        "started_at": started,
        "finished_at": 0,
        "exit_code": None,
        "error": None,
    }
    _write_update_status(st)

    if os.environ.get("RDX_DRY_UPDATE") == "1":
        log_file.write_text(f"== Dry-run update to {target_version or 'latest'} from {repo}@{branch}\nUpgrade complete (dry-run).\n", encoding="utf-8")
        st.update({"state": "completed", "finished_at": int(time.time()), "exit_code": 0})
        _write_update_status(st)
        return _read_update_status()

    py_bin = sys.executable or "python3"
    runner_script = f"""#!/usr/bin/env bash
set -uo pipefail
STATUS_FILE={json.dumps(str(status_file))}
LOG_FILE={json.dumps(str(log_file))}
export RDX_REPO={json.dumps(repo)}
export RDX_BRANCH={json.dumps(branch)}
RAW_URL="https://raw.githubusercontent.com/${{RDX_REPO}}/${{RDX_BRANCH}}/install.sh?t=${{started}}"
if command -v curl >/dev/null 2>&1; then
  curl -fsSL "$RAW_URL" | bash -s -- --upgrade >"$LOG_FILE" 2>&1
  RC=$?
elif command -v wget >/dev/null 2>&1; then
  wget -qO- "$RAW_URL" | bash -s -- --upgrade >"$LOG_FILE" 2>&1
  RC=$?
else
  echo "ERROR: curl or wget is required." >"$LOG_FILE"
  RC=1
fi
{json.dumps(py_bin)} - "$STATUS_FILE" "$RC" << 'PYEOF'
import json, sys, time
from pathlib import Path
sf = Path(sys.argv[1])
rc = int(sys.argv[2])
try:
    d = json.loads(sf.read_text(encoding="utf-8"))
except Exception:
    d = {{}}
d["state"] = "completed" if rc == 0 else "failed"
d["finished_at"] = int(time.time())
d["exit_code"] = rc
d["error"] = None if rc == 0 else f"Upgrade script exited with code {{rc}}"
tmp = sf.with_suffix(".tmp")
tmp.write_text(json.dumps(d), encoding="utf-8")
tmp.replace(sf)
PYEOF
exit "$RC"
"""
    runner_file.write_text(runner_script, encoding="utf-8")
    os.chmod(runner_file, 0o700)

    launched = False
    if IS_LINUX and shutil.which("systemd-run"):
        unit_name = f"rdx-updater-{started}"
        res = subprocess.run(
            ["systemd-run", "--user", f"--unit={unit_name}", "--collect", "--no-block", "bash", str(runner_file)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        launched = res.returncode == 0

    if not launched:
        subprocess.Popen(
            ["bash", str(runner_file)],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return _read_update_status()


@app.get("/api/system/update-check")
async def h_update_check(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    force = req.query_params.get("force", "").lower() in ("1", "true", "yes")
    repo, branch = _update_repo_branch()
    now_ts = time.time()
    cached = _UPDATE_CACHE.get("data")
    if not force and cached and (now_ts - float(_UPDATE_CACHE.get("ts", 0.0))) < _UPDATE_CACHE_TTL:
        out = dict(cached)
        out["current_version"] = VERSION
        out["update_available"] = _is_newer_version(out.get("latest_version") or "", VERSION)
        out["cached"] = True
        return js(out)
    try:
        info = await asyncio.to_thread(_fetch_github_latest, repo, branch)
        out = {
            "ok": True,
            "current_version": VERSION,
            "latest_version": info["latest_version"],
            "update_available": _is_newer_version(info["latest_version"], VERSION),
            "release_url": info["release_url"],
            "release_notes": info["release_notes"],
            "published_at": info["published_at"],
            "source": info["source"],
            "checked_at": int(now_ts),
            "cached": False,
            "error": None,
        }
        _UPDATE_CACHE["ts"] = now_ts
        _UPDATE_CACHE["data"] = dict(out)
        return js(out)
    except Exception as ex:
        return js({
            "ok": False,
            "current_version": VERSION,
            "latest_version": None,
            "update_available": False,
            "release_url": f"https://github.com/{repo}/releases",
            "release_notes": "",
            "published_at": "",
            "source": "",
            "checked_at": int(now_ts),
            "cached": False,
            "error": str(ex),
        })


@app.get("/api/system/update-status")
async def h_update_status(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js(_read_update_status())


@app.post("/api/system/update")
async def h_system_update(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    target_version = str(d.get("target_version") or "").strip().lstrip("vV")[:32]
    repo, branch = _update_repo_branch()
    async with _UPDATE_LOCK:
        cur = _read_update_status()
        if cur.get("state") == "running":
            return err("An update is already in progress", 409)
        try:
            st = await asyncio.to_thread(_launch_self_update, repo, branch, target_version)
        except Exception as ex:
            return err(str(ex), 400)
        event("update", f"In-app update started by {s['username']} (target: {target_version or 'latest'})")
        _UPDATE_CACHE["ts"] = 0.0
        return js({"ok": True, "status": st})


@app.get("/api/services")
async def h_services(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js({"services": await service_visibility()})


def _desktop_session_info() -> dict:
    """Structured desktop-session/capture status for diagnostics."""
    return get_adapter().desktop_session_info()


@app.get("/api/diagnostics")
async def h_diagnostics(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js({
        "version": VERSION,
        "hostname": socket.gethostname(),
        "python": sys.version.split()[0],
        "host_fingerprint": host_fingerprint(),
        "x11_available": x_available(),
        "platform": PLATFORM_NAME,
        "x11vnc_installed": bool(shutil.which("x11vnc")) if IS_LINUX else x_available(),
        "desktop_session": _desktop_session_info(),
        "webrtc_available": webrtc_available(),
        "vpn": vpn_status(),
        "public_access": get_public_access_state(),
        "desktop_status": DESK.status(),
        "active_terminals": len([t for t in TERMS.values() if t.alive]),
        "services": await service_visibility(),
    })


# ---------------------------------------------------------------- app launch shortcuts
SAFE_SHORTCUT_BINS = {
    "nemo": "Nemo File Manager",
    "firefox": "Firefox Browser",
    "chromium": "Chromium Browser",
    "xfce4-terminal": "XFCE Terminal",
    "gnome-terminal": "GNOME Terminal",
    "code": "VS Code",
    "xed": "Text Editor",
    "gedit": "Text Editor",
}


@app.get("/api/shortcuts")
async def h_shortcuts_list(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    rows = q("SELECT id, name, cmd, icon FROM app_shortcuts WHERE uid=? ORDER BY created ASC", s["uid"]).fetchall()
    sugg = get_adapter().shortcut_suggestions()
    return js({"shortcuts": [dict(r) for r in rows], "suggestions": [{"cmd": k, "name": v} for k, v in sugg.items() if get_adapter().shortcut_exists(k)]})


@app.post("/api/shortcuts")
async def h_shortcuts_add(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    name = str(d.get("name", "")).strip()[:40]
    cmd = str(d.get("cmd", "")).strip().split()[0] if d.get("cmd") else ""
    if not name or not re.fullmatch(r"[a-zA-Z0-9._-]+", cmd):
        return err("Provide a valid shortcut name and executable command")
    sid = secrets.token_hex(4)
    q("INSERT INTO app_shortcuts(id, uid, name, cmd, icon, created) VALUES(?,?,?,?,?,?)", sid, s["uid"], name, cmd, "cmd", now())
    return js({"ok": True, "id": sid, "name": name, "cmd": cmd})


@app.delete("/api/shortcuts/{sid}")
async def h_shortcuts_del(req: Request, sid: str):
    s, e = require_auth(req)
    if e:
        return e
    q("DELETE FROM app_shortcuts WHERE id=? AND uid=?", sid, s["uid"])
    return js({"ok": True})


@app.post("/api/shortcuts/{sid}/launch")
async def h_shortcuts_launch(req: Request, sid: str):
    s, e = require_auth(req)
    if e:
        return e
    row = q("SELECT * FROM app_shortcuts WHERE id=? AND uid=?", sid, s["uid"]).fetchone()
    if not row:
        return err("Shortcut not found", 404)
    if DRY_POWER:
        return js({"ok": True, "dry": True, "cmd": row["cmd"]})
    ok_launch, msg_launch = await get_adapter().launch_shortcut(row["cmd"])
    if not ok_launch:
        code_launch = 409 if "session" in msg_launch.lower() else 404
        return err(msg_launch, code_launch)
    event("action", f"Launched {row['name']}")
    return js({"ok": True})


# ---------------------------------------------------------------- Public Access & E2EE
@app.get("/api/public-access")
async def h_pa_get(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    st = get_public_access_state()
    st["relay_tunnel"] = RELAY_TUNNEL.status()
    return js(st)


@app.post("/api/public-access/diagnose")
async def h_pa_diagnose(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    row = q("SELECT relay_url FROM public_access WHERE id=1").fetchone()
    diag = diagnose_network(
        local_v4=d.get("local_ipv4"),
        public_v4=d.get("public_ipv4"),
        public_v6=d.get("public_ipv6"),
        port_open=d.get("port_open"),
        relay_configured=bool(row and row["relay_url"]),
    )
    q("UPDATE public_access SET last_check=?, last_status=? WHERE id=1", now(), json.dumps(diag))
    return js(diag)


@app.put("/api/public-access")
async def h_pa_put(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    u = q("SELECT pw FROM users WHERE id=?", s["uid"]).fetchone()
    if not await acheck_pw(str(d.get("password", "")), u["pw"]):
        return err("Enter your password to change Public Access settings", 403)
    state = update_public_access_config(d)
    await RELAY_TUNNEL.sync_from_db()
    state["relay_tunnel"] = RELAY_TUNNEL.status()
    event("security", f"Public Access {'enabled' if state['enabled'] else 'disabled'} ({state['active_method']})")
    return js(state)


@app.post("/api/public-access/ddns-update")
async def h_pa_ddns(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    row = q("SELECT ddns_provider, ddns_domain, ddns_token FROM public_access WHERE id=1").fetchone()
    diag = diagnose_network()
    res = update_ddns_record(row["ddns_provider"], row["ddns_domain"], row["ddns_token"], diag.get("public_ipv4", ""))
    return js(res, status=200 if res.get("ok") else 400)


@app.get("/api/e2ee/identity")
async def h_e2ee_identity(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js({"host_fingerprint": host_fingerprint(), "relay_tunnel": RELAY_TUNNEL.status()})


# ---------------------------------------------------------------- terminals
@app.get("/api/terminals")
async def h_terms(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js([t.info() for t in TERMS.values() if t.owner == s["uid"]])


@app.post("/api/terminals")
async def h_term_new(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    if len([t for t in TERMS.values() if t.alive]) >= 12:
        return err("Too many open terminals (max 12)")
    tid = secrets.token_hex(3)
    t = Term(
        tid,
        str(d.get("name") or next_term_name(s["uid"], "bash"))[:30],
        bounded_int(d.get("cols"), 80, 20, 500),
        bounded_int(d.get("rows"), 24, 5, 300),
        s["uid"],
    )
    TERMS[tid] = t
    event("terminal", f"Terminal {t.name} started")
    return js(t.info())


@app.patch("/api/terminals/{tid}")
async def h_term_patch(req: Request, tid: str):
    s, e = require_auth(req)
    if e:
        return e
    t = TERMS.get(tid)
    if not t:
        return err("Not found", 404)
    if t.owner != s["uid"]:
        return err("Forbidden", 403)
    d = await body(req)
    t.name = str(d.get("name", t.name))[:30] or t.name
    return js(t.info())


@app.delete("/api/terminals/{tid}")
async def h_term_del(req: Request, tid: str):
    s, e = require_auth(req)
    if e:
        return e
    t = TERMS.get(tid)
    if not t:
        return js({"ok": True})
    if t.owner != s["uid"]:
        return err("Forbidden", 403)
    TERMS.pop(tid, None)
    t.kill()
    return js({"ok": True})


@app.websocket("/ws/term/{tid}")
async def ws_term(ws: WebSocket, tid: str):
    if not same_origin(ws):
        await ws.close(code=4403)
        return
    s = cur_session(ws.cookies)
    if not s:
        await ws.close(code=4401)
        return
    ticket = ws.query_params.get("ticket")
    if not ticket or not consume_ws_ticket(ticket, s["uid"], "term", session_id=s["id"], host=ws.headers.get("host", "")):
        await ws.close(code=4401)
        return
    t = TERMS.get(tid)
    if not t:
        await ws.close(code=4404)
        return
    if t.owner != s["uid"]:
        await ws.close(code=4403)
        return
    if len(t.clients) > 10:
        await ws.close(code=4429)
        return

    await ws.accept()
    cl = TermClient(ws.send_bytes, ws.send_text)
    t.clients.add(cl)
    try:
        cols = int(ws.query_params.get("cols", 0))
        rows = int(ws.query_params.get("rows", 0))
        if cols and rows:
            t.resize(cols, rows)
    except ValueError:
        pass
    if t.buf:
        cl.send(bytes(t.buf))
    if not t.alive:
        cl.send(json.dumps({"t": "exit", "code": t.code}))

    _last_sess_chk = time.time()
    try:
        while True:
            if time.time() - _last_sess_chk > 3.0:
                _last_sess_chk = time.time()
                if not q("SELECT id FROM sess WHERE id=? AND uid=? AND exp>?", s["id"], s["uid"], now()).fetchone():
                    await ws.close(code=4401)
                    break
            try:
                msg = await asyncio.wait_for(ws.receive(), timeout=3.0)
            except asyncio.TimeoutError:
                continue
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                t.write(msg["bytes"])
            elif msg.get("text") is not None:
                try:
                    j = json.loads(msg["text"])
                except Exception:
                    continue
                if j.get("t") == "resize":
                    t.resize(bounded_int(j.get("cols"), 80, 20, 500), bounded_int(j.get("rows"), 24, 5, 300))
    except WebSocketDisconnect:
        pass
    finally:
        t.clients.discard(cl)
        cl.close()


# ---------------------------------------------------------------- VNC remote desktop
_ACTIVE_VNC_SOCKETS: dict = {}


@app.post("/api/vnc/desktop/start")
async def h_vnc_start(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    if not DESK.is_connection_approved(s["uid"], s["id"], s["trusted_id"]):
        rec, is_new = DESK.request_approval(s["uid"], s["id"], s["label"] or "Browser", client_ip(req), "direct")
        if is_new:
            event("security", f"Desktop approval requested by {s['label']} ({client_ip(req)})")
            await _send_alert("RemotelyDEX Desktop Approval", f"{s['username']} requested desktop access from {s['label']} ({client_ip(req)})")
        return err("Waiting for host owner approval before starting desktop", 403, approval_required=True, request_id=rec["id"], approval_status=rec["status"])
    DESK.cancel_idle_stop()
    if DESK.running():
        if DESK.owner is not None and DESK.owner != s["uid"]:
            return err("That session is in use by another account", 403)
        if DESK.refs == 0:
            DESK.arm_start_timeout()
        return js({"ok": True, "password": DESK.pw or "", "profile": DESK.profile, "desktop": DESK.status()})
    msg = await DESK.ensure()
    if msg:
        return err(msg, 503)
    DESK.owner = s["uid"]
    if DESK.refs == 0:
        DESK.arm_start_timeout()
    return js({"ok": True, "password": DESK.pw or "", "profile": DESK.profile, "desktop": DESK.status()})


@app.get("/api/vnc/desktop/approval/{rid}")
async def h_vnc_approval_status(req: Request, rid: str):
    s, e = require_auth(req)
    if e:
        return e
    rec = DESK.get_approval(rid)
    if not rec or rec["uid"] != s["uid"] or rec["session_key"] != s["id"]:
        return err("Approval request not found", 404)
    return js({"ok": True, "status": rec["status"], "request_id": rec["id"]})


@app.get("/api/vnc/desktop/state")
async def h_vnc_state(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js({"ok": True, "desktop": DESK.status()})


@app.post("/api/vnc/desktop/stop")
async def h_vnc_stop(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    if DESK.running() and DESK.owner is not None and DESK.owner != s["uid"]:
        return err("Forbidden", 403)
    d = await body(req)
    force_all = bool(d.get("force_all"))
    if force_all:
        if DESK.require_approval and not DESK.is_connection_approved(s["uid"], s["id"], s["trusted_id"]):
            return err("Untrusted session cannot stop all viewers", 403)
        for vid, info in list(_ACTIVE_VNC_SOCKETS.items()):
            try:
                await info["ws"].close(code=4400)
            except Exception:
                pass
            _ACTIVE_VNC_SOCKETS.pop(vid, None)
        DESK.viewers.clear()
        DESK.refs = 0
        await RELAY_TUNNEL.stop_vnc_streams()
        await DESK.stop()
        DESK.crashed = False
        return js({"ok": True, "stopped": True, "remaining_viewers": 0})
    for vid, info in list(_ACTIVE_VNC_SOCKETS.items()):
        if info.get("session_id") == s["id"]:
            try:
                await info["ws"].close(code=4400)
            except Exception:
                pass
            _ACTIVE_VNC_SOCKETS.pop(vid, None)
            DESK.release_viewer(vid)
    if DESK.refs == 0:
        await RELAY_TUNNEL.stop_vnc_streams()
        await DESK.stop()
        DESK.crashed = False
    return js({"ok": True, "stopped": DESK.refs == 0, "remaining_viewers": DESK.refs})


@app.get("/api/vnc/desktop/monitors")
async def h_vnc_monitors(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js({"monitors": await list_monitors(), "profiles": QUALITY_PROFILES, "active_profile": DESK.profile})


@app.post("/api/vnc/desktop/profile")
async def h_vnc_profile(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    prof = str(d.get("profile", "balanced"))
    if prof not in QUALITY_PROFILES:
        return err("Unknown profile", 400)
    DESK.profile = prof
    return js({"ok": True, "profile": prof, "settings": QUALITY_PROFILES[prof]})


@app.websocket("/ws/vnc/desktop")
async def ws_vnc(ws: WebSocket):
    if not same_origin(ws):
        await ws.close(code=4403)
        return
    s = cur_session(ws.cookies)
    if not s:
        await ws.close(code=4401)
        return
    ticket = ws.query_params.get("ticket")
    if not ticket or not consume_ws_ticket(ticket, s["uid"], "vnc", session_id=s["id"], host=ws.headers.get("host", "")):
        await ws.close(code=4401)
        return
    if not DESK.is_connection_approved(s["uid"], s["id"], s["trusted_id"]):
        await ws.close(code=4403)
        return
    if DESK.running() and DESK.owner is not None and DESK.owner != s["uid"]:
        await ws.close(code=4403)
        return
    if not DESK.running():
        await ws.close(code=4409)
        return

    subproto = "binary" if "binary" in ws.headers.get("sec-websocket-protocol", "") else None
    await ws.accept(subprotocol=subproto)
    try:
        r, w = await DESK.connect()
    except OSError:
        await ws.close()
        return

    sk = w.get_extra_info("socket")
    try:
        if sk and sk.family in (socket.AF_INET, socket.AF_INET6):
            sk.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        pass

    vid = DESK.acquire_viewer(s["uid"], s["id"])
    _ACTIVE_VNC_SOCKETS[vid] = {"ws": ws, "session_id": s["id"], "uid": s["uid"]}
    rfb_filter = RfbClientFilter(DESK)

    async def up():
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                try:
                    filtered = rfb_filter.filter_bytes(msg["bytes"])
                except ValueError:
                    break
                if filtered:
                    w.write(filtered)
                    await w.drain()

    async def down():
        while True:
            d = await r.read(65536)
            if not d:
                break
            await ws.send_bytes(d)

    async def watch_sess():
        while True:
            await asyncio.sleep(3.0)
            if not q("SELECT id FROM sess WHERE id=? AND uid=? AND exp>?", s["id"], s["uid"], now()).fetchone():
                break

    ts = [asyncio.ensure_future(up()), asyncio.ensure_future(down()), asyncio.ensure_future(watch_sess())]
    try:
        await asyncio.wait(ts, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in ts:
            t.cancel()
        await asyncio.gather(*ts, return_exceptions=True)
        w.close()
        _ACTIVE_VNC_SOCKETS.pop(vid, None)
        DESK.release_viewer(vid)
        try:
            await ws.close()
        except Exception:
            pass


# ---------------------------------------------------------------- actions + power
def lock_cmds():
    return [["cinnamon-screensaver-command", "--lock"], ["loginctl", "lock-session"], ["xdg-screensaver", "lock"]]


@app.post("/api/action/{a}")
async def h_action(req: Request, a: str):
    s, e = require_auth(req)
    if e:
        return e
    env = dict(os.environ, DISPLAY=MAIN_DISPLAY, XAUTHORITY=XAUTH)
    if DRY_POWER:
        return js({"ok": True, "dry": True})
    if a == "lock":
        ok_act, msg_act = await get_adapter().lock_screen()
        if ok_act:
            event("action", "Screen locked")
            return js({"ok": True})
        return err(msg_act or "Could not lock the screen", 500)
    if a == "mute":
        ok_act, msg_act = await get_adapter().toggle_mute()
        if ok_act:
            invalidate_audio_cache()
            audio = await audio_state()
            return js({"ok": True, "audio": audio})
        return err(msg_act or "No audio control found", 500)
    return err("Unknown action", 404)


@app.post("/api/power/{a}/token")
async def h_power_token(req: Request, a: str):
    s, e = require_auth(req)
    if e:
        return e
    if a not in ("restart", "shutdown", "sleep"):
        return err("Unknown", 404)
    return js({"ok": True, "token": issue_power_token(s["uid"], a)})


@app.post("/api/power/{a}")
async def h_power(req: Request, a: str):
    s, e = require_auth(req)
    if e:
        return e
    if a not in ("restart", "shutdown", "sleep"):
        return err("Unknown", 404)
    rk = f"power:{s['uid']}"
    w = check_rate_keys(rk)
    if w:
        return err("Too many attempts. Try again in %d s." % w, 429, wait=w)
    d = await body(req)
    u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
    if not await acheck_pw(str(d.get("password", "")), u["pw"]):
        record_fail(rk)
        return err("Wrong password", 403)
    if u["totp_enabled"]:
        step = verify_totp(u["totp_secret"], str(d.get("totp_code", "")), u["totp_last_step"] or 0)
        if step is None:
            record_fail(rk)
            return err("Enter your 6-digit 2FA code to confirm power action", 403)
        q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
    if not take_power_token(s["uid"], a, str(d.get("token", ""))):
        record_fail(rk)
        return err("Confirmation expired or invalid. Try again.", 403)
    clear_rate_keys(rk)
    event("power", a.capitalize() + " requested")

    async def go():
        await asyncio.sleep(1.2)
        if DRY_POWER:
            return
        code, out = await get_adapter().power_action(a)
        if code != 0:
            print("power failed:", out, file=sys.stderr)

    asyncio.ensure_future(go())
    return js({"ok": True})




# ---------------------------------------------------------------- Security Checkup, Approvals, Idle Lock, Notifications, Performance, Backup
@app.get("/api/security/checkup")
async def h_security_checkup(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    u = q("SELECT totp_enabled FROM users WHERE id=?", s["uid"]).fetchone()
    pa = q("SELECT enabled, mode, relay_url, relay_host_id FROM public_access WHERE id=1").fetchone()
    pk_count = q("SELECT COUNT(*) c FROM webauthn_creds WHERE uid=?", s["uid"]).fetchone()["c"]
    rem_codes = q("SELECT COUNT(*) c FROM backup_codes WHERE uid=? AND used=0", s["uid"]).fetchone()["c"]
    sess_count = q("SELECT COUNT(*) c FROM sess WHERE uid=? AND exp>?", s["uid"], now()).fetchone()["c"]
    td_count = q("SELECT COUNT(*) c FROM trusted_devices WHERE uid=? AND revoked=0", s["uid"]).fetchone()["c"]
    https_on = is_https(req)
    totp_on = bool(u and u["totp_enabled"])
    pub_on = bool(pa and pa["enabled"])
    relay_pinned = bool(pa and pa["relay_url"] and pa["relay_host_id"] and host_fingerprint())
    rp_configured = bool(RP_ID and RP_ORIGIN)
    DESK.sync_settings_from_db()

    warnings = []
    if pub_on and not https_on and (pa["mode"] != "relay"):
        warnings.append("Public Access is enabled over plain HTTP; place RemotelyDEX behind a TLS reverse proxy.")
    if pub_on and not totp_on:
        warnings.append("Public Access is enabled without TOTP MFA.")
    if pub_on and not rp_configured:
        warnings.append("RDX_RP_ID and RDX_RP_ORIGIN are not explicitly set for WebAuthn behind a reverse proxy.")
    ds = get_adapter().desktop_session_info()
    if not ds.get("capture_supported"):
        warnings.append(ds.get("guidance") or "Desktop capture is unavailable on this host.")

    items = [
        {"id": "https", "label": "Encrypted HTTPS transport", "ok": https_on,
         "detail": "Active (Secure cookies enabled)" if https_on else "Plain HTTP (fine on Tailscale; use HTTPS reverse proxy for internet)"},
        {"id": "totp", "label": "Two-Factor Authentication (TOTP)", "ok": totp_on,
         "detail": f"Enabled ({rem_codes} single-use recovery codes)" if totp_on else "Disabled — enable before exposing Public Access"},
        {"id": "passkey", "label": "Passkeys (WebAuthn)", "ok": pk_count > 0,
         "detail": f"{pk_count} registered" if pk_count else "None registered — add a passkey for phishing-resistant login"},
        {"id": "relay_pin", "label": "Relay host identity pinned", "ok": (not pub_on) or relay_pinned,
         "detail": f"Pinned Ed25519 key ({host_fingerprint()[:14]}…)" if relay_pinned else "Relay not configured (Private mode)"},
        {"id": "public", "label": "Public Access exposure", "ok": (not pub_on) or totp_on,
         "detail": "Off (Private VPN/LAN only)" if not pub_on else ("Enabled with MFA" if totp_on else "Enabled without MFA!")},
        {"id": "desktop_guard", "label": "Desktop idle lock & approval", "ok": DESK.idle_lock_min > 0 or DESK.require_approval,
         "detail": f"Idle lock: {DESK.idle_lock_min}m · Approval: {'On' if DESK.require_approval else 'Off'} · View-only: {'On' if DESK.view_only else 'Off'}"},
        {"id": "webauthn_origin", "label": "WebAuthn RP & Origin pinning", "ok": (not pub_on) or rp_configured,
         "detail": f"Fixed RP_ID={RP_ID}" if rp_configured else "Localhost/trusted-host mode (set RDX_RP_ID & RDX_RP_ORIGIN for custom domains)"},
    ]
    return js({
        "score": sum(1 for i in items if i["ok"]),
        "total": len(items),
        "items": items,
        "active_sessions": sess_count,
        "trusted_devices": td_count,
        "warnings": warnings,
    })


@app.post("/api/security/lockdown")
async def h_security_lockdown(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
    if not await acheck_pw(str(d.get("password", "")), u["pw"]):
        return err("Enter your password to trigger Emergency Lockdown", 403)
    if u["totp_enabled"]:
        step = verify_totp(u["totp_secret"], str(d.get("totp_code", "")), u["totp_last_step"] or 0)
        if step is None:
            return err("Enter your 6-digit 2FA code to confirm Emergency Lockdown", 403)
        q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
    q("UPDATE public_access SET enabled=0 WHERE id=1")
    await RELAY_TUNNEL.sync_from_db()
    await RELAY_TUNNEL.revoke_all("Emergency lockdown")
    q("UPDATE users SET session_epoch=COALESCE(session_epoch,1)+1 WHERE id=?", s["uid"])
    q("DELETE FROM sess WHERE uid=?", s["uid"])
    DESK.clear_approvals()
    await DESK.stop()
    event("security", "Emergency lockdown activated: all sessions revoked & public access disabled")
    resp = js({"ok": True})
    resp.delete_cookie("rdx", path="/")
    return resp


@app.get("/api/audit/export")
async def h_audit_export(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["type", "timestamp", "actor_or_kind", "ip", "label", "method", "outcome_or_message"])
    for r in q("SELECT ts, username, ip, label, method, outcome, conn_type FROM login_history ORDER BY id DESC LIMIT 200").fetchall():
        w.writerow(["login", r["ts"], r["username"], r["ip"], r["label"], f"{r['method']} ({r['conn_type']})", r["outcome"]])
    for r in q("SELECT ts, kind, msg FROM events ORDER BY id DESC LIMIT 200").fetchall():
        w.writerow(["event", r["ts"], r["kind"], "", "", "", r["msg"]])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="remotelydex-audit.csv"', "Cache-Control": "no-store"},
    )


@app.post("/api/vnc/desktop/settings")
async def h_vnc_settings(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    DESK.sync_settings_from_db()
    weakening = False
    if "view_only" in d and DESK.view_only and not bool(d["view_only"]):
        weakening = True
    if "require_approval" in d and DESK.require_approval and not bool(d["require_approval"]):
        weakening = True
    if "trust_approved_devices" in d and not DESK.trust_approved_devices and bool(d["trust_approved_devices"]):
        weakening = True
    if "idle_lock_min" in d:
        new_il = bounded_int(d["idle_lock_min"], 15, 0, 240)
        if DESK.idle_lock_min > 0 and (new_il == 0 or new_il > DESK.idle_lock_min):
            weakening = True
    if weakening:
        rk = f"desk_set:{s['uid']}"
        w = check_rate_keys(rk)
        if w:
            return err("Too many attempts. Try again in %d s." % w, 429, wait=w)
        u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
        if not await acheck_pw(str(d.get("password", "")), u["pw"]):
            record_fail(rk)
            return err("Enter your password to relax desktop protection", 403)
        if u["totp_enabled"]:
            code = str(d.get("totp_code", "")).strip()
            step = verify_totp(u["totp_secret"], code, u["totp_last_step"] or 0) if code else None
            if step is None and not (code and await _consume_backup_code(u["id"], code)):
                record_fail(rk)
                return err("Enter your 6-digit 2FA or recovery code to relax desktop protection", 403)
            if step is not None:
                q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
        clear_rate_keys(rk)
    if "view_only" in d:
        DESK.view_only = bool(d["view_only"])
        q("UPDATE app_settings SET view_only=? WHERE id=1", 1 if DESK.view_only else 0)
    if "require_approval" in d:
        DESK.require_approval = bool(d["require_approval"])
        q("UPDATE app_settings SET require_approval=? WHERE id=1", 1 if DESK.require_approval else 0)
    if "trust_approved_devices" in d:
        DESK.trust_approved_devices = bool(d["trust_approved_devices"])
        q("UPDATE app_settings SET trust_approved_devices=? WHERE id=1", 1 if DESK.trust_approved_devices else 0)
    if "idle_lock_min" in d:
        DESK.idle_lock_min = bounded_int(d["idle_lock_min"], 15, 0, 240)
        q("UPDATE app_settings SET idle_lock_min=? WHERE id=1", DESK.idle_lock_min)
    if "cursor_mode" in d:
        cm = str(d["cursor_mode"])
        if cm in CURSOR_MODES:
            DESK.cursor_mode = cm
            q("UPDATE app_settings SET cursor_mode=? WHERE id=1", cm)
    if "shared" in d:
        DESK.shared = bool(d["shared"])
    if "active_monitor" in d:
        DESK.active_monitor = str(d["active_monitor"])[:40]
    return js({"ok": True, "desktop": DESK.status()})


@app.get("/api/desktop/approvals")
async def h_desktop_approvals(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js({"approvals": DESK.list_approvals(s["uid"]), "require_approval": DESK.require_approval})


@app.post("/api/desktop/approvals/{rid}/approve")
async def h_desktop_approve(req: Request, rid: str):
    s, e = require_auth(req)
    if e:
        return e
    rk = f"desk_approve:{s['uid']}"
    w = check_rate_keys(rk)
    if w:
        return err("Too many approval attempts. Try again in %d s." % w, 429, wait=w)
    if DESK.require_approval and not DESK.is_connection_approved(s["uid"], s["id"], s["trusted_id"]):
        return err("Untrusted or unapproved session cannot approve desktop requests", 403)
    d = await body(req)
    u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
    if not await acheck_pw(str(d.get("password", "")), u["pw"]):
        record_fail(rk)
        return err("Enter your password to approve this connection", 403)
    if u["totp_enabled"]:
        code = str(d.get("totp_code", "")).strip()
        step = verify_totp(u["totp_secret"], code, u["totp_last_step"] or 0)
        if step is not None:
            q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
        elif not (code and await _consume_backup_code(u["id"], code)):
            record_fail(rk)
            return err("Enter a valid 2FA code to approve this connection", 403)
    clear_rate_keys(rk)
    rec = DESK.resolve_approval(
        rid, s["uid"], True, approver_session_key=s["id"], approver_trusted_id=s["trusted_id"]
    )
    if not rec:
        return err("Approval request not found", 404)
    if rec.get("error") == "self_approval_forbidden":
        return err("Cannot approve your own desktop connection from the same session", 403)
    if rec.get("error") == "approver_not_trusted":
        return err("Untrusted or unapproved session cannot approve desktop requests", 403)
    if rec.get("error") == "already_resolved":
        return err("Approval request already resolved", 409)
    if rec.get("error") == "expired":
        event("security", f"Desktop approval request expired ({rid})")
        return err("Approval request expired", 410)
    event("security", f"Desktop connection approved for {rec['device_label']} ({rec['ip']})")
    if rec.get("session_key", "").startswith("relay:"):
        await RELAY_TUNNEL.notify_approval_result(s["uid"], rec["session_key"], rec["id"], True, rec["status"])
    return js({"ok": True, "request": rec})


@app.post("/api/desktop/approvals/{rid}/reject")
async def h_desktop_reject(req: Request, rid: str):
    s, e = require_auth(req)
    if e:
        return e
    rec = DESK.resolve_approval(rid, s["uid"], False, approver_session_key=s["id"])
    if not rec:
        return err("Approval request not found", 404)
    if rec.get("error") == "already_resolved":
        return err("Approval request already resolved", 409)
    if rec.get("error") == "expired":
        event("security", f"Desktop approval request expired ({rid})")
        return err("Approval request expired", 410)
    event("security", f"Desktop connection rejected for {rec['device_label']} ({rec['ip']})")
    if rec.get("session_key", "").startswith("relay:"):
        await RELAY_TUNNEL.notify_approval_result(s["uid"], rec["session_key"], rec["id"], False, rec["status"])
    return js({"ok": True, "request": rec})


@app.post("/api/desktop/lock")
async def h_desktop_lock(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    DESK.lock_desktop()
    event("security", "Remote desktop locked (idle/manual lock)")
    return js({"ok": True, "desktop": DESK.status()})


@app.post("/api/desktop/unlock")
async def h_desktop_unlock(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    rk = f"desk_unlock:{s['uid']}"
    w = check_rate_keys(rk)
    if w:
        return err("Too many unlock attempts. Try again in %d s." % w, 429, wait=w)
    d = await body(req)
    u = q("SELECT * FROM users WHERE id=?", s["uid"]).fetchone()
    if not await acheck_pw(str(d.get("password", "")), u["pw"]):
        record_fail(rk)
        return err("Enter your password to unlock remote desktop", 403)
    if u["totp_enabled"]:
        code = str(d.get("totp_code", "")).strip()
        step = verify_totp(u["totp_secret"], code, u["totp_last_step"] or 0) if code else None
        if step is None and not (code and await _consume_backup_code(u["id"], code)):
            record_fail(rk)
            return err("Enter your 6-digit 2FA or recovery code to unlock remote desktop", 403)
        if step is not None:
            q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
    clear_rate_keys(rk)
    DESK.unlock_desktop()
    event("security", "Remote desktop unlocked")
    return js({"ok": True, "desktop": DESK.status()})


@app.get("/api/notifications/settings")
async def h_notif_get(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    return js(_notification_cfg())


@app.put("/api/notifications/settings")
async def h_notif_put(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    n_new = 1 if d.get("notify_new_device", True) else 0
    n_fail = 1 if d.get("notify_failed_login", True) else 0
    ntfy = str(d.get("ntfy_url", "")).strip()[:256]
    hook = str(d.get("alert_webhook", "")).strip()[:256]
    if ntfy and not ntfy.startswith(("http://", "https://")):
        return err("ntfy URL must start with http:// or https://")
    if hook and not hook.startswith(("http://", "https://")):
        return err("Webhook URL must start with http:// or https://")
    q(
        "UPDATE app_settings SET notify_new_device=?, notify_failed_login=?, ntfy_url=?, alert_webhook=? WHERE id=1",
        n_new, n_fail, ntfy, hook,
    )
    event("security", "Notification settings updated")
    return js(_notification_cfg())


@app.get("/api/performance/test")
async def h_perf_test(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    t0 = time.perf_counter()
    m = meminfo()
    cpu_now = SAMP.cpu[-1] if SAMP.cpu else None
    t1 = time.perf_counter()
    return js({
        "measured_at": now(),
        "server_sample_ms": round((t1 - t0) * 1000, 2),
        "cpu_percent": cpu_now,
        "memory_used_mb": round(m["used"] / (1024 * 1024), 1),
        "memory_total_mb": round(m["total"] / (1024 * 1024), 1),
        "x11_available": x_available(),
        "x11vnc_installed": bool(shutil.which("x11vnc")),
        "desktop_session": _desktop_session_info(),
        "desktop_running": DESK.running(),
        "active_profile": DESK.profile,
        "profiles": QUALITY_PROFILES,
        "relay_tunnel": RELAY_TUNNEL.status(),
    })


@app.get("/api/backup/export")
async def h_backup_export(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    u = q("SELECT prefs FROM users WHERE id=?", s["uid"]).fetchone()
    shortcuts = [dict(r) for r in q("SELECT name, cmd, icon FROM app_shortcuts WHERE uid=?", s["uid"]).fetchall()]
    pa = q("SELECT mode, custom_domain, ddns_provider, ddns_domain, relay_url FROM public_access WHERE id=1").fetchone()
    return js({
        "version": VERSION,
        "exported_at": now(),
        "prefs": json.loads(u["prefs"] or "{}") if u else {},
        "shortcuts": shortcuts,
        "public_access_nonsecret": dict(pa) if pa else {},
    })


@app.post("/api/backup/restore")
async def h_backup_restore(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    d = await body(req)
    if isinstance(d.get("prefs"), dict):
        q("UPDATE users SET prefs=? WHERE id=?", json.dumps(d["prefs"], separators=(",", ":")), s["uid"])
    if isinstance(d.get("shortcuts"), list):
        q("DELETE FROM app_shortcuts WHERE uid=?", s["uid"])
        for sc in d["shortcuts"][:20]:
            name = str(sc.get("name", "")).strip()[:40]
            cmd = str(sc.get("cmd", "")).strip().split()[0] if sc.get("cmd") else ""
            if name and re.fullmatch(r"[a-zA-Z0-9._-]+", cmd):
                q("INSERT INTO app_shortcuts(id, uid, name, cmd, icon, created) VALUES(?,?,?,?,?,?)",
                  secrets.token_hex(4), s["uid"], name, cmd, "cmd", now())
    event("security", "Settings backup restored")
    return js({"ok": True})


@app.get("/api/backup/database")
async def h_backup_db(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    import tempfile
    tmp_path = os.path.join(tempfile.gettempdir(), f"rdx-db-backup-{now()}.db")
    src_conn = get_db()
    dst_conn = sqlite3.connect(tmp_path)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
    try:
        data = open(tmp_path, "rb").read()
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    event("security", "Database backup downloaded")
    return Response(
        content=data,
        media_type="application/x-sqlite3",
        headers={"Content-Disposition": 'attachment; filename="remotelydex-backup.db"', "Cache-Control": "no-store"},
    )


@app.get("/api/backup/list")
async def h_backup_list(req: Request):
    s, e = require_auth(req)
    if e:
        return e
    bdir = DATA_DIR.parent / "backups"
    items = []
    if bdir.is_dir():
        for p in sorted(bdir.iterdir(), reverse=True)[:20]:
            items.append({"name": p.name, "mtime": int(p.stat().st_mtime)})
    return js({"backups": items})

# ---------------------------------------------------------------- static & PWA
def _static_file(rel: str) -> Response:
    f = (WEB_DIR / rel).resolve()
    if WEB_DIR.resolve() not in f.parents or not f.is_file():
        return Response(status_code=404)
    ct = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
    if f.suffix in (".mjs", ".js"):
        ct = "text/javascript"
    elif f.suffix == ".svg":
        ct = "image/svg+xml"
    elif f.suffix == ".webmanifest":
        ct = "application/manifest+json"
    cache = "no-cache" if (f.suffix in (".js", ".css", ".html") and "vendor" not in rel) else "public, max-age=86400"
    return FileResponse(f, media_type=ct, headers={"Cache-Control": cache})


@app.get("/")
async def h_index(req: Request):
    if BASE and req.url.path == BASE:
        return RedirectResponse(BASE + "/")
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/sw.js")
async def h_sw():
    return _static_file("sw.js")


@app.get("/manifest.webmanifest")
async def h_manifest():
    return _static_file("manifest.webmanifest")


@app.get("/assets/{p:path}")
async def h_assets(p: str):
    return _static_file("assets/" + p)


@app.get("/vendor/{p:path}")
async def h_vendor(p: str):
    return _static_file("vendor/" + p)


@app.get("/fonts/{p:path}")
async def h_fonts(p: str):
    return _static_file("fonts/" + p)


def main():
    print(f"RemotelyDEX {VERSION} listening on http://{HOST}:{PORT}{BASE or ''}", flush=True)
    uvicorn.run(app, host=HOST, port=PORT, workers=1, log_level="warning", ws="wsproto")
