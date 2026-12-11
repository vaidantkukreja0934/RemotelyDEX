#!/usr/bin/env python3
"""RemotelyDEX Zero-Trust Authenticated Relay Server (v1.0.3).

Security model:
  1. Hosts authenticate via Ed25519 challenge-response over /relay/host/{host_id}.
     First successful registration pins `host_id -> host_id_pub` persistently on disk
     to prevent hijacking across relay restarts.
     Optional RDX_RELAY_TOKEN enforces an operator HMAC enrollment secret.
  2. Browser clients open /r/{host_id}, obtain a short-lived (60s) single-use
     pairing ticket via POST /r/{host_id}/ticket (rate-limited per-IP & per-host, Origin-checked),
     and connect to /relay/client/{host_id}?ticket=...
  3. Relay isolates each `host_id` and assigns per-connection `client_id`s.
  4. Relay forwards ONLY opaque E2EE handshake/ciphertext envelopes and never
     possesses session keys or bypasses host application authentication.
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time
from pathlib import Path
from typing import Dict

from cryptography.hazmat.primitives.asymmetric import ed25519
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
import uvicorn

app = FastAPI(title="RemotelyDEX Zero-Trust Relay", docs_url=None, redoc_url=None)

RELAY_DIR = Path(__file__).resolve().parent
WEB_DIR = RELAY_DIR.parent / "web"
RELAY_TOKEN = os.environ.get("RDX_RELAY_TOKEN", "")
ALLOWED_ORIGINS = {
    h.strip().lower()
    for h in os.environ.get("RDX_RELAY_ALLOWED_ORIGINS", "").split(",")
    if h.strip()
}
TRUSTED_PROXIES = {
    p.strip()
    for p in os.environ.get("RDX_RELAY_TRUSTED_PROXIES", "127.0.0.1,::1").split(",")
    if p.strip()
}
TICKET_SECRET = os.environ.get("RDX_RELAY_TICKET_SECRET", "").encode() or secrets.token_bytes(32)
MAX_CLIENTS_PER_HOST = int(os.environ.get("RDX_RELAY_MAX_CLIENTS", "10"))
# 128 KiB covers a 32 KiB VNC chunk or 64 KiB terminal chunk after base64 + E2EE
# expansion, while bounding per-connection memory.
MAX_FRAME_BYTES = int(os.environ.get("RDX_RELAY_MAX_FRAME_BYTES", "131072"))
HOST_ID_RE = re.compile(r"^rdx-[a-f0-9]{12,32}$")


class _FrameRejected(Exception):
    pass


async def _recv_frame(ws: WebSocket) -> str:
    """Receive one text frame, rejecting binary and oversized frames."""
    msg = await ws.receive()
    if msg["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(msg.get("code", 1000))
    data = msg.get("text")
    if data is None:
        raise _FrameRejected("binary frames are not supported")
    if len(data.encode("utf-8", "ignore")) > MAX_FRAME_BYTES:
        raise _FrameRejected("frame too large")
    return data


def _default_keys_path() -> Path:
    env_p = os.environ.get("RDX_RELAY_KEYS_FILE", "").strip()
    if env_p:
        return Path(env_p)
    base = Path(os.environ.get("RDX_DATA", str(Path.home() / ".local/share/remotelydex/data")))
    return base / "relay-pinned-keys.json"


KEYS_FILE = _default_keys_path()

HOSTS: Dict[str, WebSocket] = {}
PINNED_KEYS: Dict[str, bytes] = {}
CLIENTS: Dict[str, Dict[str, WebSocket]] = {}
USED_NONCES: Dict[str, float] = {}
USED_TICKETS: Dict[str, float] = {}
TICKET_EPOCH: Dict[str, int] = {}
IP_RATE: Dict[str, list] = {}
STATS = {"started_at": int(time.time()), "frames_relayed": 0, "bytes_relayed": 0, "rejected": 0}


def _unb64u(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _load_pinned_keys() -> None:
    if not KEYS_FILE.exists():
        return
    if not KEYS_FILE.is_file():
        raise RuntimeError(f"Relay pinned keys path is not a regular file: {KEYS_FILE}")
    try:
        raw = json.loads(KEYS_FILE.read_text(encoding="utf-8"))
    except Exception as ex:
        raise RuntimeError(f"Corrupted relay pinned keys file {KEYS_FILE}: {ex}") from ex
    if not isinstance(raw, dict):
        raise RuntimeError(f"Invalid relay pinned keys format in {KEYS_FILE}")
    for hid, b64 in raw.items():
        if not HOST_ID_RE.match(str(hid)) or not isinstance(b64, str):
            raise RuntimeError(f"Invalid entry in relay pinned keys file {KEYS_FILE}")
        pub = _unb64u(b64)
        if len(pub) != 32:
            raise RuntimeError(f"Invalid key length in relay pinned keys file {KEYS_FILE}")
        PINNED_KEYS[hid] = pub
    try:
        os.chmod(KEYS_FILE, 0o600)
    except OSError:
        pass


def _save_pinned_keys() -> None:
    KEYS_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {hid: _b64u(pub) for hid, pub in PINNED_KEYS.items()}
    fd, tmp = tempfile.mkstemp(prefix=".rdx-keys-", dir=str(KEYS_FILE.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, KEYS_FILE)
    except Exception as ex:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise RuntimeError(f"Failed to persist relay pinned keys to {KEYS_FILE}: {ex}") from ex


_load_pinned_keys()


def _client_ip(headers, client_host: str) -> str:
    peer = client_host or "?"
    xf = headers.get("x-forwarded-for", "")
    if xf and peer in TRUSTED_PROXIES:
        parts = [p.strip() for p in xf.split(",") if p.strip()]
        for addr in reversed(parts):
            if addr not in TRUSTED_PROXIES:
                return addr
        if parts:
            return parts[0]
    return peer


def _rate_ok(ip: str, limit: int = 30, window: int = 60) -> bool:
    now_t = time.time()
    q = IP_RATE.setdefault(ip, [])
    while q and q[0] <= now_t - window:
        q.pop(0)
    if len(q) >= limit:
        return False
    q.append(now_t)
    if len(IP_RATE) > 5000:
        for k in list(IP_RATE.keys()):
            if not IP_RATE[k] or IP_RATE[k][-1] <= now_t - window:
                IP_RATE.pop(k, None)
    return True


def _origin_ok(headers) -> bool:
    origin = headers.get("origin")
    if not origin:
        return True
    oh = re.sub(r"^https?://", "", origin).split("/")[0].lower()
    host = headers.get("host", "").lower()
    xfh = headers.get("x-forwarded-host", "").lower()
    if oh and oh in (host, xfh):
        return True
    return oh in ALLOWED_ORIGINS


def _prune_replay():
    now_t = time.time()
    if len(USED_NONCES) > 2000:
        for k, exp in list(USED_NONCES.items()):
            if exp < now_t:
                USED_NONCES.pop(k, None)
    if len(USED_TICKETS) > 2000:
        for k, exp in list(USED_TICKETS.items()):
            if exp < now_t:
                USED_TICKETS.pop(k, None)


def _issue_ticket(host_id: str, ttl: int = 60) -> str:
    exp = int(time.time()) + ttl
    jti = secrets.token_hex(12)
    epoch = int(TICKET_EPOCH.get(host_id, 0))
    payload = f"{host_id}|{exp}|{jti}|{epoch}".encode("ascii")
    sig = hmac.new(TICKET_SECRET, payload, hashlib.sha256).digest()
    return f"{_b64u(payload)}.{_b64u(sig)}"


def _verify_and_consume_ticket(ticket: str, expected_host_id: str) -> bool:
    try:
        p_b64, s_b64 = ticket.split(".", 1)
        payload = _unb64u(p_b64)
        sig = _unb64u(s_b64)
        expected_sig = hmac.new(TICKET_SECRET, payload, hashlib.sha256).digest()
        if not hmac.compare_digest(sig, expected_sig):
            return False
        hid, exp_s, jti, epoch_s = payload.decode("ascii").split("|", 3)
        if hid != expected_host_id:
            return False
        if int(epoch_s) != int(TICKET_EPOCH.get(expected_host_id, 0)):
            return False
        exp = int(exp_s)
        if exp < int(time.time()):
            return False
        if jti in USED_TICKETS:
            return False
        _prune_replay()
        USED_TICKETS[jti] = float(exp)
        return True
    except Exception:
        return False


@app.get("/health")
async def health():
    return JSONResponse({
        "ok": True,
        "service": "remotelydex-relay",
        "version": "1.0.3",
        "connected_hosts": len(HOSTS),
        "pinned_hosts": len(PINNED_KEYS),
        "frames_relayed": STATS["frames_relayed"],
        "bytes_relayed": STATS["bytes_relayed"],
        "rejected": STATS["rejected"],
    })


@app.get("/r/{host_id}")
async def relay_portal(req: Request, host_id: str):
    if not HOST_ID_RE.match(host_id):
        return HTMLResponse("<h1>Invalid RemotelyDEX Host ID</h1>", status_code=404)
    online = host_id in HOSTS
    if WEB_DIR.is_dir() and (WEB_DIR / "index.html").is_file():
        html = (WEB_DIR / "index.html").read_text()
        inject = f'<meta name="rdx-relay-host" content="{host_id}"><meta name="rdx-relay-online" content="{1 if online else 0}">'
        html = html.replace("</head>", inject + "\n</head>")
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})
    status_txt = "Host online — ready for E2EE pairing." if online else "Host is currently offline."
    return HTMLResponse(
        f"<!doctype html><html><head><meta charset='utf-8'><title>RemotelyDEX Relay — {host_id}</title>"
        f"<meta name='rdx-relay-host' content='{host_id}'></head>"
        f"<body style='font-family:sans-serif;background:#090b10;color:#f3f5f9;padding:40px'>"
        f"<h2>RemotelyDEX Relay</h2><p>Host: <code>{host_id}</code></p><p>{status_txt}</p></body></html>",
        status_code=200 if online else 503,
        headers={"Cache-Control": "no-store"},
    )


@app.post("/r/{host_id}/ticket")
async def relay_ticket(req: Request, host_id: str):
    if not _origin_ok(req.headers):
        STATS["rejected"] += 1
        return JSONResponse({"error": "Forbidden origin"}, status_code=403)
    ip = _client_ip(req.headers, req.client.host if req.client else "?")
    if not _rate_ok(f"tkt:{ip}", limit=20, window=60) or not _rate_ok(f"tkt-host:{host_id}", limit=40, window=60):
        STATS["rejected"] += 1
        return JSONResponse({"error": "Rate limit exceeded"}, status_code=429)
    if not HOST_ID_RE.match(host_id) or host_id not in HOSTS:
        return JSONResponse({"error": "Host not connected"}, status_code=404)
    return JSONResponse(
        {"ticket": _issue_ticket(host_id, ttl=60), "expires_in": 60},
        headers={"Cache-Control": "no-store"},
    )


def _static_web(rel: str) -> Response:
    if not WEB_DIR.is_dir():
        return Response(status_code=404)
    f = (WEB_DIR / rel).resolve()
    if WEB_DIR.resolve() not in f.parents or not f.is_file():
        return Response(status_code=404)
    return FileResponse(f)


@app.get("/sw.js")
async def h_sw():
    return _static_web("sw.js")


@app.get("/manifest.webmanifest")
async def relay_manifest():
    return _static_web("manifest.webmanifest")


@app.get("/assets/{p:path}")
async def relay_assets(p: str):
    return _static_web("assets/" + p)


@app.get("/vendor/{p:path}")
async def relay_vendor(p: str):
    return _static_web("vendor/" + p)


@app.get("/fonts/{p:path}")
async def relay_fonts(p: str):
    return _static_web("fonts/" + p)


@app.websocket("/relay/host/{host_id}")
async def ws_relay_host(ws: WebSocket, host_id: str):
    ip = _client_ip(ws.headers, ws.client.host if ws.client else "?")
    if not HOST_ID_RE.match(host_id) or not _rate_ok(f"host:{ip}", limit=20, window=60):
        STATS["rejected"] += 1
        await ws.close(code=4403)
        return

    await ws.accept()
    nonce = secrets.token_bytes(24)
    nonce_b64 = _b64u(nonce)
    exp = int(time.time()) + 30
    await ws.send_text(json_dumps({"t": "auth_challenge", "nonce": nonce_b64, "exp": exp}))

    try:
        raw = await _recv_frame(ws)
        msg = json.loads(raw)
        if msg.get("t") != "auth_response":
            raise ValueError("Expected auth_response")
        if int(time.time()) > exp or nonce_b64 in USED_NONCES:
            raise ValueError("Challenge expired or replayed")
        _prune_replay()
        USED_NONCES[nonce_b64] = float(exp)

        pub_raw = _unb64u(str(msg.get("host_id_pub", "")))
        sig_raw = _unb64u(str(msg.get("sig", "")))
        if len(pub_raw) != 32:
            raise ValueError("Invalid Ed25519 public key")

        # Key pinning: once a host_id registers a public key, another key cannot hijack it
        pinned = PINNED_KEYS.get(host_id)
        if pinned is not None and not hmac.compare_digest(pinned, pub_raw):
            raise ValueError("Host identity key mismatch")

        transcript = f"rdx-relay-host-auth-v1|{host_id}|{nonce_b64}|{exp}".encode("ascii")
        pub_key = ed25519.Ed25519PublicKey.from_public_bytes(pub_raw)
        pub_key.verify(sig_raw, transcript)

        if RELAY_TOKEN:
            mac_got = _unb64u(str(msg.get("hmac", "")))
            mac_want = hmac.new(RELAY_TOKEN.encode("utf-8"), transcript, hashlib.sha256).digest()
            if not hmac.compare_digest(mac_got, mac_want):
                raise ValueError("Invalid relay enrollment token")

        if pinned is None:
            PINNED_KEYS[host_id] = pub_raw
            try:
                _save_pinned_keys()
            except Exception:
                PINNED_KEYS.pop(host_id, None)
                raise
        await ws.send_text('{"t":"auth_ok"}')
    except Exception as ex:
        STATS["rejected"] += 1
        try:
            await ws.send_text(json_dumps({"t": "auth_error", "error": str(ex)}))
        except Exception:
            pass
        await ws.close(code=4401)
        return

    old = HOSTS.get(host_id)
    if old and old is not ws:
        try:
            await old.close(code=4000)
        except Exception:
            pass
    HOSTS[host_id] = ws
    CLIENTS.setdefault(host_id, {})

    try:
        while True:
            try:
                raw = await _recv_frame(ws)
            except _FrameRejected:
                STATS["rejected"] += 1
                await ws.close(code=1009)
                return
            try:
                frame = json.loads(raw)
            except Exception:
                continue
            if frame.get("t") == "revoke_tickets":
                TICKET_EPOCH[host_id] = int(TICKET_EPOCH.get(host_id, 0)) + 1
                continue
            cid = frame.get("client_id")
            if not cid:
                continue
            target = CLIENTS.get(host_id, {}).get(cid)
            if not target:
                continue
            if frame.get("t") == "client_kick":
                try:
                    await target.send_text(json_dumps({"t": "relay_error", "error": frame.get("reason", "Session ended")}))
                    await target.close(code=4401)
                except Exception:
                    pass
                CLIENTS[host_id].pop(cid, None)
                continue
            STATS["frames_relayed"] += 1
            STATS["bytes_relayed"] += len(raw)
            try:
                await target.send_text(raw)
            except Exception:
                CLIENTS[host_id].pop(cid, None)
    except WebSocketDisconnect:
        pass
    finally:
        if HOSTS.get(host_id) is ws:
            HOSTS.pop(host_id, None)
            for cws in list(CLIENTS.get(host_id, {}).values()):
                try:
                    await cws.send_text('{"t":"relay_error","error":"Host disconnected"}')
                    await cws.close(code=4001)
                except Exception:
                    pass
            CLIENTS.pop(host_id, None)


@app.websocket("/relay/client/{host_id}")
async def ws_relay_client(ws: WebSocket, host_id: str):
    ip = _client_ip(ws.headers, ws.client.host if ws.client else "?")
    if not _origin_ok(ws.headers) or not _rate_ok(f"cli:{ip}", limit=30, window=60):
        STATS["rejected"] += 1
        await ws.close(code=4403)
        return
    if not HOST_ID_RE.match(host_id) or host_id not in HOSTS:
        STATS["rejected"] += 1
        await ws.close(code=4404)
        return
    ticket = ws.query_params.get("ticket", "")
    if not _verify_and_consume_ticket(ticket, host_id):
        STATS["rejected"] += 1
        await ws.close(code=4401)
        return
    if len(CLIENTS.get(host_id, {})) >= MAX_CLIENTS_PER_HOST:
        STATS["rejected"] += 1
        await ws.close(code=4429)
        return

    await ws.accept()
    cid = secrets.token_hex(8)
    CLIENTS.setdefault(host_id, {})[cid] = ws

    try:
        host_ws = HOSTS.get(host_id)
        if not host_ws:
            await ws.close(code=4404)
            return
        await host_ws.send_text(json_dumps({"t": "client_join", "client_id": cid}))
        await ws.send_text(json_dumps({"t": "relay_paired", "client_id": cid, "host_id": host_id}))

        while True:
            try:
                raw = await _recv_frame(ws)
            except _FrameRejected:
                STATS["rejected"] += 1
                await ws.close(code=1009)
                break
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            msg["client_id"] = cid
            out = json.dumps(msg, separators=(",", ":"))
            if len(out.encode("utf-8", "ignore")) > MAX_FRAME_BYTES:
                STATS["rejected"] += 1
                await ws.close(code=1009)
                break
            host_ws = HOSTS.get(host_id)
            if not host_ws:
                await ws.send_text('{"t":"relay_error","error":"Host disconnected"}')
                break
            STATS["frames_relayed"] += 1
            STATS["bytes_relayed"] += len(out)
            await host_ws.send_text(out)
    except WebSocketDisconnect:
        pass
    finally:
        CLIENTS.get(host_id, {}).pop(cid, None)
        host_ws = HOSTS.get(host_id)
        if host_ws:
            try:
                await host_ws.send_text(json_dumps({"t": "client_leave", "client_id": cid}))
            except Exception:
                pass


def json_dumps(obj) -> str:
    return json.dumps(obj, separators=(",", ":"))


class _JsonHelper:
    @staticmethod
    def dumps_safe(obj) -> str:
        return json_dumps(obj)


json.dumps_safe = _JsonHelper.dumps_safe  # type: ignore


def main():
    p = argparse.ArgumentParser(description="RemotelyDEX Zero-Trust Authenticated Relay")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8775)
    args = p.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning", ws="wsproto")


if __name__ == "__main__":
    main()
