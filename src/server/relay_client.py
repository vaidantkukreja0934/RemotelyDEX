"""Host-side Zero-Trust E2EE Relay Tunnel Manager (v1.0.3).

Connects outbound from the RemotelyDEX host to the configured relay server
when Public Access is enabled in relay/auto mode, authenticates the host via
Ed25519 challenge-response, and terminates per-client E2EE sessions +
application authentication before bridging VNC or terminal traffic.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import re
import ssl
import time
from typing import Dict, Optional
from urllib.parse import urlparse

from wsproto import WSConnection
from wsproto.connection import ConnectionType
from wsproto.events import CloseConnection, Message, Ping, Pong, Request, TextMessage

from .db import event, log_login, now, q
from .desktop import DESK, RfbClientFilter
from .e2ee import E2EESession, _b64u, _unb64u, host_public_key_b64u, load_or_create_host_identity
from .monitor import SAMP, meminfo
from .security import DUMMY_PW, acheck_pw, check_rate_keys, clear_rate_keys, record_fail, verify_totp
from .terminal import TCOUNT, TERMS, Term, TermClient

# Must match the relay's frame cap; a 64 KiB terminal chunk fits after encoding.
MAX_FRAME_BYTES = 131072


def wrap_e2ee_frame(sess: E2EESession, payload: dict, client_id: str = "") -> str:
    pt = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    seq, iv, ct = sess.encrypt(pt)
    obj = {
        "t": "e2ee_frame",
        "seq": seq,
        "iv": base64.b64encode(iv).decode("ascii"),
        "ct": base64.b64encode(ct).decode("ascii"),
    }
    if client_id:
        obj["client_id"] = client_id
    return json.dumps(obj, separators=(",", ":"))


def unwrap_e2ee_frame(sess: E2EESession, frame: dict) -> dict:
    seq = int(frame["seq"])
    iv = base64.b64decode(frame["iv"])
    ct = base64.b64decode(frame["ct"])
    pt = sess.decrypt(seq, iv, ct)
    return json.loads(pt.decode("utf-8"))


async def _relay_consume_backup_code(uid: int, code: str) -> bool:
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


def _bounded_int(v, default: int, lo: int, hi: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


class _RelayClientSession:
    def __init__(self, cid: str):
        self.cid = cid
        self.e2ee: Optional[E2EESession] = None
        self.uid: Optional[int] = None
        self.username: str = ""
        self.session_epoch: int = 0
        self._epoch_checked_at: float = 0.0
        self.created_at: float = time.time()
        self.last_seen: float = time.time()
        self.vnc_reader: Optional[asyncio.StreamReader] = None
        self.vnc_writer: Optional[asyncio.StreamWriter] = None
        self.vnc_task: Optional[asyncio.Task] = None
        self.rfb_filter: Optional[RfbClientFilter] = None
        self.pending_approval_id: str = ""
        self.approval_watch_task: Optional[asyncio.Task] = None
        self.term_id: Optional[str] = None
        self.term_client: Optional[TermClient] = None
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=64)
        self.worker_task: Optional[asyncio.Task] = None
        self.vnc_lock = asyncio.Lock()

    def is_session_valid(self) -> bool:
        if self.uid is None:
            return False
        t = time.time()
        if t - self.created_at > 12 * 3600 or t - self.last_seen > 1800:
            return False
        if t - self._epoch_checked_at < 5.0:
            return True
        u = q("SELECT session_epoch FROM users WHERE id=?", self.uid).fetchone()
        ok = bool(u and int(u["session_epoch"] or 1) == self.session_epoch)
        if ok:
            self._epoch_checked_at = t
        return ok

    def close_vnc(self):
        if self.approval_watch_task:
            self.approval_watch_task.cancel()
            self.approval_watch_task = None
        if self.pending_approval_id and self.uid is not None:
            DESK.cancel_approval(self.uid, f"relay:{self.cid}")
            self.pending_approval_id = ""
        if self.vnc_task:
            self.vnc_task.cancel()
            self.vnc_task = None
        if self.vnc_writer:
            try:
                self.vnc_writer.close()
            except Exception:
                pass
            self.vnc_writer = None
            self.vnc_reader = None
            DESK.release()
        self.rfb_filter = None

    async def close(self):
        if self.worker_task:
            self.worker_task.cancel()
            self.worker_task = None
        self.close_vnc()
        if self.term_client and self.term_id and self.term_id in TERMS:
            term = TERMS[self.term_id]
            term.clients.discard(self.term_client)
            self.term_client.close()
            self.term_client = None
            if not term.clients:
                TERMS.pop(self.term_id, None)
                term.kill()
            self.term_id = None
        self.uid = None
        self.e2ee = None


class RelayTunnelManager:
    def __init__(self):
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self._connected = False
        self._relay_url = ""
        self._host_id = ""
        self._relay_secret = ""
        self._clients: Dict[str, _RelayClientSession] = {}
        self._ws_writer: Optional[asyncio.StreamWriter] = None
        self._ws_conn: Optional[WSConnection] = None
        self._send_lock = asyncio.Lock()
        self.last_error = ""

    def status(self) -> dict:
        return {
            "running": self._running,
            "connected": self._connected,
            "relay_url": self._relay_url,
            "host_id": self._host_id,
            "active_clients": len(self._clients),
            "last_error": self.last_error,
        }

    async def sync_from_db(self):
        row = q("SELECT enabled, mode, relay_url, relay_host_id, relay_secret FROM public_access WHERE id=1").fetchone()
        if not row or not row["enabled"] or not row["relay_url"] or row["mode"] == "direct":
            await self.stop()
            return
        url = row["relay_url"].strip().rstrip("/")
        hid = row["relay_host_id"].strip()
        sec = (row["relay_secret"] or "").strip()
        if not hid:
            await self.stop()
            return
        if self._running and self._relay_url == url and self._host_id == hid:
            return
        await self.stop()
        self._relay_url = url
        self._host_id = hid
        self._relay_secret = sec
        self._running = True
        self._task = asyncio.ensure_future(self._run_loop())

    async def stop(self):
        self._running = False
        self._connected = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except BaseException:
                pass
            self._task = None
        await self.revoke_all("Public access disabled")
        if self._ws_writer:
            try:
                self._ws_writer.close()
            except Exception:
                pass
            self._ws_writer = None

    async def stop_vnc_streams(self):
        for cs in list(self._clients.values()):
            had_vnc = bool(cs.vnc_writer or cs.vnc_task)
            cs.close_vnc()
            if had_vnc:
                await self._send_enc(cs, {"t": "vnc_closed"})

    async def revoke_all(self, reason: str = "Session revoked"):
        for cid, cs in list(self._clients.items()):
            if self._connected:
                await self._send_json({"t": "client_kick", "client_id": cid, "reason": reason})
            await cs.close()
            self._clients.pop(cid, None)

    async def revoke_uid(self, uid: int, reason: str = "Session revoked"):
        """Revoke every relay stream authorized by this account.

        Relay login is username/password based, so the account is the finest
        association available between a browser session and a relay tunnel.
        """
        revoked = False
        for cid, cs in list(self._clients.items()):
            if cs.uid != uid:
                continue
            revoked = True
            if self._connected:
                await self._send_json({"t": "client_kick", "client_id": cid, "reason": reason})
            await cs.close()
            self._clients.pop(cid, None)
        if revoked and self._connected:
            try:
                await self._send_json({"t": "revoke_tickets"})
            except Exception:
                pass

    async def _send_json(self, obj: dict):
        if not self._ws_conn or not self._ws_writer:
            return
        text = json.dumps(obj, separators=(",", ":"))
        if len(text.encode("utf-8", "ignore")) > MAX_FRAME_BYTES:
            event("error", "Outbound relay frame exceeded the size limit and was dropped")
            return
        async with self._send_lock:
            try:
                data = self._ws_conn.send(Message(data=text))
                self._ws_writer.write(data)
                await self._ws_writer.drain()
            except Exception:
                pass

    async def _run_loop(self):
        backoff = 1.0
        while self._running:
            try:
                await self._connect_once()
                backoff = 1.0
            except asyncio.CancelledError:
                break
            except Exception as ex:
                self.last_error = str(ex)
                self._connected = False
            for cs in list(self._clients.values()):
                await cs.close()
            self._clients.clear()
            if not self._running:
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 20.0)

    async def _connect_once(self):
        parsed = urlparse(self._relay_url)
        use_tls = parsed.scheme in ("https", "wss")
        host = parsed.hostname
        port = parsed.port or (443 if use_tls else 80)
        base_path = parsed.path.rstrip("/")
        target = f"{base_path}/relay/host/{self._host_id}"

        ssl_ctx = ssl.create_default_context() if use_tls else None
        reader, writer = await asyncio.open_connection(host, port, ssl=ssl_ctx)
        self._ws_writer = writer
        ws = WSConnection(ConnectionType.CLIENT)
        self._ws_conn = ws

        host_hdr = host if parsed.port is None else f"{host}:{port}"
        writer.write(ws.send(Request(host=host_hdr, target=target)))
        await writer.drain()

        buf = ""
        authed = False
        try:
            while self._running:
                chunk = await reader.read(65536)
                if not chunk:
                    break
                ws.receive_data(chunk)
                for ev in ws.events():
                    if isinstance(ev, Ping):
                        writer.write(ws.send(Pong(payload=ev.payload)))
                        await writer.drain()
                    elif isinstance(ev, CloseConnection):
                        return
                    elif isinstance(ev, TextMessage):
                        buf += ev.data
                        if len(buf.encode("utf-8", "ignore")) > MAX_FRAME_BYTES:
                            raise ValueError("Relay sent an oversized frame")
                        if ev.message_finished:
                            raw = buf
                            buf = ""
                            msg = json.loads(raw)
                            if not authed:
                                st = await self._handle_auth(msg)
                                if st == "error":
                                    return
                                if st == "ok":
                                    authed = True
                                    self._connected = True
                                    self.last_error = ""
                            else:
                                await self._handle_message(msg)
        finally:
            self._connected = False
            self._ws_conn = None
            try:
                writer.close()
            except Exception:
                pass
            self._ws_writer = None

    async def _handle_auth(self, msg: dict) -> str:
        t = msg.get("t")
        if t == "auth_challenge":
            nonce_b64 = msg["nonce"]
            exp = int(msg["exp"])
            priv = load_or_create_host_identity()
            transcript = f"rdx-relay-host-auth-v1|{self._host_id}|{nonce_b64}|{exp}".encode("ascii")
            sig = priv.sign(transcript)
            resp = {
                "t": "auth_response",
                "host_id_pub": host_public_key_b64u(),
                "sig": _b64u(sig),
            }
            if self._relay_secret:
                resp["hmac"] = _b64u(hmac.new(self._relay_secret.encode("utf-8"), transcript, hashlib.sha256).digest())
            await self._send_json(resp)
            return "pending"
        if t == "auth_ok":
            return "ok"
        self.last_error = msg.get("error", "Relay authentication failed")
        return "error"

    async def _handle_message(self, msg: dict):
        t = msg.get("t")
        cid = msg.get("client_id", "")
        if not cid:
            return

        if t == "client_join":
            old_cs = self._clients.pop(cid, None)
            if old_cs:
                await old_cs.close()
            cs_new = _RelayClientSession(cid)
            async def _worker(s: _RelayClientSession):
                try:
                    while True:
                        inner_msg = await s.queue.get()
                        await self._dispatch_inner(s, inner_msg)
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass
            cs_new.worker_task = asyncio.ensure_future(_worker(cs_new))
            self._clients[cid] = cs_new
            return

        if t == "client_leave":
            cs = self._clients.pop(cid, None)
            if cs:
                await cs.close()
            return

        cs = self._clients.get(cid)
        if not cs:
            return

        if t == "e2ee_hello":
            try:
                sess = E2EESession()
                hs = sess.handshake(str(msg.get("client_eph_pub", "")), client_id=cid)
                cs.e2ee = sess
                await self._send_json({"t": "e2ee_welcome", "client_id": cid, **hs})
            except Exception as ex:
                await self._send_json({"t": "client_kick", "client_id": cid, "reason": f"Invalid E2EE handshake: {ex}"})
                await cs.close()
                self._clients.pop(cid, None)
            return

        if t == "e2ee_frame":
            if not cs.e2ee or not cs.e2ee.established:
                return
            try:
                inner = unwrap_e2ee_frame(cs.e2ee, msg)
            except Exception as ex:
                await self._send_json({"t": "client_kick", "client_id": cid, "reason": f"E2EE frame error: {ex}"})
                await cs.close()
                self._clients.pop(cid, None)
                return
            try:
                cs.queue.put_nowait(inner)
            except asyncio.QueueFull:
                await self._send_json({"t": "client_kick", "client_id": cid, "reason": "Client queue overflow"})
                await cs.close()
                self._clients.pop(cid, None)

    async def _send_enc(self, cs: _RelayClientSession, payload: dict):
        if cs.e2ee and cs.e2ee.established and not cs.e2ee.is_expired():
            frame_str = wrap_e2ee_frame(cs.e2ee, payload, client_id=cs.cid)
            await self._send_json(json.loads(frame_str))

    async def _start_vnc_for_client(self, cs: _RelayClientSession):
        # Approval notifications and vnc_request messages can race on the same client.
        async with cs.vnc_lock:
            await self._start_vnc_for_client_locked(cs)

    async def _start_vnc_for_client_locked(self, cs: _RelayClientSession):
        if cs.vnc_writer:
            await self._send_enc(cs, {"t": "vnc_ready", "password": DESK.pw or ""})
            return
        if not DESK.running():
            err_msg = await DESK.ensure()
            if err_msg:
                await self._send_enc(cs, {"t": "vnc_error", "error": err_msg})
                return
            DESK.owner = cs.uid
        elif DESK.owner is not None and DESK.owner != cs.uid:
            await self._send_enc(cs, {"t": "vnc_error", "error": "Desktop in use by another account"})
            return
        try:
            r, w = await DESK.connect()
        except OSError as ex:
            await self._send_enc(cs, {"t": "vnc_error", "error": f"VNC connect failed: {ex}"})
            return
        DESK.cancel_idle_stop()
        DESK.acquire()
        cs.vnc_reader = r
        cs.vnc_writer = w
        cs.rfb_filter = RfbClientFilter(DESK)

        async def _pump_vnc():
            try:
                while True:
                    chunk = await r.read(32768)
                    if not chunk:
                        break
                    await self._send_enc(cs, {"t": "vnc_data", "b64": base64.b64encode(chunk).decode("ascii")})
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
            finally:
                await self._send_enc(cs, {"t": "vnc_closed"})

        # Send vnc_ready BEFORE starting the RFB stream pump so the browser never receives vnc_data before onopen
        await self._send_enc(cs, {"t": "vnc_ready", "password": DESK.pw or ""})
        cs.vnc_task = asyncio.ensure_future(_pump_vnc())

    async def notify_approval_result(self, uid: int, session_key: str, request_id: str, approved: bool, status: str = ""):
        for cs in list(self._clients.values()):
            if cs.uid == uid and f"relay:{cs.cid}" == session_key:
                if cs.approval_watch_task:
                    cs.approval_watch_task.cancel()
                    cs.approval_watch_task = None
                cs.pending_approval_id = ""
                if approved:
                    await self._send_enc(cs, {
                        "t": "vnc_approval_result",
                        "request_id": request_id,
                        "approved": True,
                        "status": "approved",
                    })
                    await self._start_vnc_for_client(cs)
                else:
                    await self._send_enc(cs, {
                        "t": "vnc_approval_result",
                        "request_id": request_id,
                        "approved": False,
                        "status": status or "rejected",
                        "error": "Host owner denied the desktop connection request.",
                    })

    async def _dispatch_inner(self, cs: _RelayClientSession, inner: dict):
        it = inner.get("t")

        if it == "ping":
            await self._send_enc(cs, {"t": "pong", "ts": now()})
            return

        if it == "auth_login":
            un = str(inner.get("username", "")).strip().lower()
            pw = str(inner.get("password", ""))
            totp = str(inner.get("totp_code", "")).strip()
            keys = ("relay_host", f"relay_user:{un}" if un else "", f"relay:{cs.cid}")
            w = check_rate_keys(*keys)
            if w:
                await self._send_enc(cs, {"t": "auth_result", "ok": False, "error": f"Too many attempts ({w}s)"})
                return
            u = q("SELECT * FROM users WHERE username=?", un).fetchone()
            ok = (await acheck_pw(pw, u["pw"])) if u else ((await acheck_pw(pw, DUMMY_PW)) and False)
            if not ok:
                record_fail(*keys)
                log_login(un or "unknown", "relay", "Relay E2EE", "password", "failed", "public_relay")
                await asyncio.sleep(0.3)
                await self._send_enc(cs, {"t": "auth_result", "ok": False, "error": "Wrong username or password"})
                return
            if not u["totp_enabled"]:
                log_login(u["username"], "relay", "Relay E2EE", "password", "blocked_no_mfa", "public_relay")
                await self._send_enc(cs, {
                    "t": "auth_result",
                    "ok": False,
                    "mfa_setup_required": True,
                    "error": "Two-Factor Authentication (TOTP) must be enabled before signing in through the public relay.",
                })
                return
            if not totp:
                await self._send_enc(cs, {"t": "auth_result", "ok": False, "mfa_required": True})
                return
            step = verify_totp(u["totp_secret"], totp, u["totp_last_step"] or 0)
            if step is None:
                if not await _relay_consume_backup_code(u["id"], totp):
                    record_fail(*keys)
                    log_login(u["username"], "relay", "Relay E2EE", "password+totp", "failed", "public_relay")
                    await asyncio.sleep(0.25)
                    await self._send_enc(cs, {"t": "auth_result", "ok": False, "error": "Invalid 2FA or recovery code"})
                    return
            else:
                q("UPDATE users SET totp_last_step=? WHERE id=?", step, u["id"])
            clear_rate_keys(*keys)
            cs.uid = u["id"]
            cs.username = u["username"]
            cs.session_epoch = int(u["session_epoch"] or 1)
            cs.last_seen = time.time()
            event("login", f"Signed in via E2EE Relay ({u['username']})")
            log_login(u["username"], "relay", "Relay E2EE", "password+totp" if u["totp_enabled"] else "password", "success", "public_relay")
            await self._send_enc(cs, {
                "t": "auth_result",
                "ok": True,
                "user": {"id": u["id"], "username": u["username"], "display": u["display"]},
            })
            return

        # Gate all host operations on application authentication & live session epoch inside the E2EE tunnel
        if not cs.is_session_valid():
            was_authed = cs.uid is not None
            await self._send_enc(cs, {"t": "error", "code": 401, "error": "Session expired or revoked"})
            if was_authed:
                await cs.close()
            return
        cs.last_seen = time.time()

        if it == "sys_info":
            m = meminfo()
            await self._send_enc(cs, {
                "t": "sys_info",
                "cpu_now": SAMP.cpu[-1] if SAMP.cpu else 0,
                "mem_used": m["used"],
                "mem_total": m["total"],
                "desktop": DESK.status(),
            })
            return

        if it == "vnc_start":
            if cs.vnc_writer:
                await self._send_enc(cs, {"t": "vnc_ready", "password": DESK.pw or ""})
                return
            if not DESK.is_connection_approved(cs.uid, f"relay:{cs.cid}"):
                req_rec, is_new = DESK.request_approval(cs.uid, f"relay:{cs.cid}", f"Relay Client ({cs.username})", "relay", "public_relay")
                cs.pending_approval_id = req_rec["id"]
                expires_in = max(1, int(req_rec["expires_at"] - time.time()))
                if is_new:
                    event("security", f"Desktop approval requested by {cs.username} via Relay")
                await self._send_enc(cs, {
                    "t": "vnc_approval_required",
                    "request_id": req_rec["id"],
                    "expires_in": expires_in,
                    "error": "Waiting for host owner approval",
                })
                if not cs.approval_watch_task or cs.approval_watch_task.done():
                    rid_watch = req_rec["id"]
                    exp_at = req_rec["expires_at"]

                    async def _watch_approval_expiry():
                        try:
                            await asyncio.sleep(max(0.5, exp_at - time.time() + 0.1))
                            rec = DESK.get_approval(rid_watch)
                            if cs.pending_approval_id == rid_watch and (not rec or rec["status"] == "expired"):
                                cs.pending_approval_id = ""
                                await self._send_enc(cs, {
                                    "t": "vnc_approval_result",
                                    "request_id": rid_watch,
                                    "approved": False,
                                    "status": "expired",
                                    "error": "Desktop approval request expired",
                                })
                        except asyncio.CancelledError:
                            pass

                    cs.approval_watch_task = asyncio.ensure_future(_watch_approval_expiry())
                return
            await self._start_vnc_for_client(cs)
            return

        if it == "vnc_cancel_approval":
            if cs.approval_watch_task:
                cs.approval_watch_task.cancel()
                cs.approval_watch_task = None
            cs.pending_approval_id = ""
            DESK.cancel_approval(cs.uid, f"relay:{cs.cid}")
            return

        if it == "vnc_data":
            if cs.vnc_writer:
                raw = base64.b64decode(inner["b64"])
                if cs.rfb_filter:
                    try:
                        raw = cs.rfb_filter.filter_bytes(raw)
                    except ValueError as ex:
                        cs.close_vnc()
                        await self._send_enc(cs, {"t": "vnc_error", "error": f"Invalid RFB message: {ex}"})
                        await self._send_enc(cs, {"t": "vnc_closed"})
                        return
                if raw:
                    cs.vnc_writer.write(raw)
                    await cs.vnc_writer.drain()
            return

        if it == "vnc_stop":
            if cs.approval_watch_task:
                cs.approval_watch_task.cancel()
                cs.approval_watch_task = None
            if cs.pending_approval_id:
                DESK.cancel_approval(cs.uid, f"relay:{cs.cid}")
                cs.pending_approval_id = ""
            if cs.vnc_task:
                cs.vnc_task.cancel()
                cs.vnc_task = None
            if cs.vnc_writer:
                cs.vnc_writer.close()
                cs.vnc_writer = None
                cs.vnc_reader = None
                DESK.release()
            return

        if it == "term_start":
            if len([t for t in TERMS.values() if t.alive]) >= 12:
                await self._send_enc(cs, {"t": "error", "code": 429, "error": "Too many open terminals (max 12)"})
                return
            cols = _bounded_int(inner.get("cols"), 80, 20, 500)
            rows = _bounded_int(inner.get("rows"), 24, 5, 300)
            TCOUNT[0] += 1
            tid = secrets.token_hex(3)
            t = Term(tid, f"relay-{TCOUNT[0]}", cols, rows, cs.uid)
            TERMS[tid] = t
            cs.term_id = tid

            async def send_b(b: bytes):
                await self._send_enc(cs, {"t": "term_data", "b64": base64.b64encode(b).decode("ascii")})

            async def send_t(txt: str):
                await self._send_enc(cs, {"t": "term_ctrl", "data": txt})

            cl = TermClient(send_b, send_t)
            cs.term_client = cl
            t.clients.add(cl)
            await self._send_enc(cs, {"t": "term_ready", "id": tid})
            return

        if it == "term_data":
            if cs.term_id and cs.term_id in TERMS:
                try:
                    TERMS[cs.term_id].write(base64.b64decode(inner.get("b64", ""), validate=True))
                except (ValueError, TypeError):
                    await self._send_enc(cs, {"t": "error", "code": 400, "error": "Invalid terminal data"})
            return

        if it == "term_resize":
            if cs.term_id and cs.term_id in TERMS:
                TERMS[cs.term_id].resize(
                    _bounded_int(inner.get("cols"), 80, 20, 500),
                    _bounded_int(inner.get("rows"), 24, 5, 300),
                )


RELAY_TUNNEL = RelayTunnelManager()
