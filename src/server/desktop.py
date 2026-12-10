"""Remote desktop VNC session manager, RFB input filter (view-only & idle lock), connection approval, and monitors."""
import asyncio
import os
import re
import secrets
import shutil
import struct
import time
from pathlib import Path
from typing import Dict, Optional

from .config import DATA_DIR, DESK_PORT, DESKTOP_IDLE, MAIN_DISPLAY, VNC_SHARED, XAUTH
from .db import now, q
from .monitor import run_quiet
from .os_adapters import IS_LINUX, get_adapter
from .rfb_native import NativeRfbServer


def x_available() -> bool:
    return get_adapter().desktop_available()


async def wait_port(port: int, proc, timeout: float = 12.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.returncode is not None:
            return False
        try:
            _, w = await asyncio.open_connection("127.0.0.1", port)
            w.close()
            return True
        except OSError:
            await asyncio.sleep(0.25)
    return False


def tail(path: Path, n: int = 6) -> str:
    try:
        return " | ".join(path.read_text(errors="ignore").strip().splitlines()[-n:])[:400]
    except Exception:
        return ""


async def list_monitors() -> list:
    """Query connected monitors via the native platform adapter."""
    return await get_adapter().list_monitors()


def webrtc_available() -> bool:
    try:
        import aiortc  # noqa: F401
        return True
    except ImportError:
        return False


QUALITY_PROFILES = {
    "low": {"label": "Low Bandwidth", "quality": 3, "compression": 7, "fps_cap": 15, "description": "Best for mobile data or slow links"},
    "balanced": {"label": "Balanced", "quality": 6, "compression": 3, "fps_cap": 30, "description": "Adaptive quality and responsiveness"},
    "high": {"label": "High Quality", "quality": 9, "compression": 0, "fps_cap": 60, "description": "Crisp text and high frame rate for fast links"},
}

CURSOR_MODES = ("most", "arrow", "none")


class RfbClientFilter:
    """Stateful RFB client-to-server frame filter enforcing host-side view-only and idle-lock.

    Passes through RFB handshake bytes, then parses client-to-server messages:
      0: SetPixelFormat (20 bytes)
      2: SetEncodings (4 + 4*n bytes)
      3: FramebufferUpdateRequest (10 bytes)
      4: KeyEvent (8 bytes) -> dropped when input blocked
      5: PointerEvent (6 bytes) -> dropped when input blocked
      6: ClientCutText (8 + len bytes) -> dropped when input blocked
    """

    def __init__(self, desk: "Desktop"):
        self.desk = desk
        self.buf = bytearray()
        self.stage = "version"  # version -> sec_choice -> vnc_auth -> client_init -> messages
        self.dropped_count = 0

    def filter_bytes(self, data: bytes) -> bytes:
        if not data:
            return b""
        self.buf.extend(data)
        out = bytearray()

        while self.buf:
            if self.stage == "version":
                if len(self.buf) < 12:
                    break
                out.extend(self.buf[:12])
                del self.buf[:12]
                self.stage = "sec_choice"
            elif self.stage == "sec_choice":
                if len(self.buf) < 1:
                    break
                sec_type = self.buf[0]
                out.append(sec_type)
                del self.buf[:1]
                # Type 2 = VNC Auth (16-byte challenge/response); Type 1 = None
                self.stage = "vnc_auth" if sec_type == 2 else "client_init"
            elif self.stage == "vnc_auth":
                if len(self.buf) < 16:
                    break
                out.extend(self.buf[:16])
                del self.buf[:16]
                self.stage = "client_init"
            elif self.stage == "client_init":
                if len(self.buf) < 1:
                    break
                out.append(self.buf[0])
                del self.buf[:1]
                self.stage = "messages"
            elif self.stage == "messages":
                mtype = self.buf[0]
                msg_len = None
                is_input = False
                if mtype == 0:  # SetPixelFormat
                    msg_len = 20
                elif mtype == 2:  # SetEncodings
                    if len(self.buf) < 4:
                        break
                    n_enc = struct.unpack(">H", self.buf[2:4])[0]
                    msg_len = 4 + 4 * n_enc
                elif mtype == 3:  # FramebufferUpdateRequest
                    msg_len = 10
                elif mtype == 4:  # KeyEvent
                    msg_len = 8
                    is_input = True
                elif mtype == 5:  # PointerEvent
                    msg_len = 6
                    is_input = True
                elif mtype == 6:  # ClientCutText
                    if len(self.buf) < 8:
                        break
                    txt_len = struct.unpack(">I", self.buf[4:8])[0]
                    msg_len = 8 + txt_len
                    is_input = True
                else:
                    # Unknown/extension client message: block if input is blocked, otherwise flush rest
                    if self.desk.is_input_blocked():
                        self.dropped_count += 1
                        self.buf.clear()
                        break
                    out.extend(self.buf)
                    self.buf.clear()
                    break

                if len(self.buf) < msg_len:
                    break
                pkt = bytes(self.buf[:msg_len])
                del self.buf[:msg_len]
                if is_input and self.desk.is_input_blocked():
                    self.dropped_count += 1
                    continue
                if is_input:
                    self.desk.touch_activity()
                out.extend(pkt)

        return bytes(out)


class VncSession:
    name = ""
    port = 0
    idle = 60
    passbin = "x11vnc"

    def __init__(self):
        self.proc = None
        self._native_rfb = None
        self.pw = None
        self.refs = 0
        self.stop_h = None
        self.lock = asyncio.Lock()
        self.owner = None
        self.crashed = False
        self.stopping = False
        self.watch_h = None
        self.profile = "balanced"
        self.view_only = False
        self.shared = VNC_SHARED
        self.active_monitor = ""
        self.cursor_mode = "most"
        self.require_approval = False
        self.trust_approved_devices = True
        self.idle_lock_min = 15
        self.locked = False
        self.last_activity = time.time()
        self.approvals: Dict[str, dict] = {}
        self.approved_sessions: Dict[str, float] = {}

    def sync_settings_from_db(self):
        try:
            row = q("SELECT * FROM app_settings WHERE id=1").fetchone()
            if row:
                self.view_only = bool(row["view_only"])
                self.require_approval = bool(row["require_approval"])
                self.trust_approved_devices = bool(row["trust_approved_devices"])
                self.idle_lock_min = int(row["idle_lock_min"])
                cm = str(row["cursor_mode"] or "most")
                self.cursor_mode = cm if cm in CURSOR_MODES else "most"
        except Exception:
            pass

    def touch_activity(self):
        self.last_activity = time.time()

    def check_idle_lock(self) -> bool:
        if self.idle_lock_min > 0 and self.running() and self.refs > 0 and not self.locked:
            if (time.time() - self.last_activity) >= self.idle_lock_min * 60:
                self.locked = True
        return self.locked

    def is_input_blocked(self) -> bool:
        self.check_idle_lock()
        return self.view_only or self.locked

    def lock_desktop(self):
        self.locked = True

    def unlock_desktop(self):
        self.locked = False
        self.last_activity = time.time()

    def _prune_approvals(self):
        t = time.time()
        for k, v in list(self.approvals.items()):
            if v["expires_at"] < t and v["status"] == "pending":
                v["status"] = "expired"
            if v["expires_at"] + 300 < t:
                self.approvals.pop(k, None)
        for k, exp in list(self.approved_sessions.items()):
            if exp < t:
                self.approved_sessions.pop(k, None)

    def is_connection_approved(self, uid: int, session_key: str, trusted_id: Optional[str] = None) -> bool:
        self.sync_settings_from_db()
        if not self.require_approval:
            return True
        if self.trust_approved_devices and trusted_id:
            row = q("SELECT id FROM trusted_devices WHERE id=? AND uid=? AND revoked=0", trusted_id, uid).fetchone()
            if row:
                return True
        self._prune_approvals()
        exp = self.approved_sessions.get(f"{uid}:{session_key}", 0)
        return exp > time.time()

    def request_approval(self, uid: int, session_key: str, device_label: str, ip: str, conn_type: str) -> dict:
        self._prune_approvals()
        for req in self.approvals.values():
            if req["uid"] == uid and req["session_key"] == session_key and req["status"] == "pending":
                return req
        rid = secrets.token_hex(6)
        t = time.time()
        rec = {
            "id": rid,
            "uid": uid,
            "session_key": session_key,
            "device_label": device_label,
            "ip": ip,
            "conn_type": conn_type,
            "status": "pending",
            "created_at": int(t),
            "expires_at": t + 60,
        }
        self.approvals[rid] = rec
        return rec

    def resolve_approval(self, rid: str, uid: int, approve: bool) -> Optional[dict]:
        self._prune_approvals()
        rec = self.approvals.get(rid)
        if not rec or rec["uid"] != uid:
            return None
        if rec["status"] != "pending":
            return rec
        if rec["expires_at"] < time.time():
            rec["status"] = "expired"
            return rec
        rec["status"] = "approved" if approve else "rejected"
        if approve:
            self.approved_sessions[f"{uid}:{rec['session_key']}"] = time.time() + 12 * 3600
        return rec

    def list_approvals(self, uid: int) -> list:
        self._prune_approvals()
        return [
            {
                "id": r["id"],
                "device_label": r["device_label"],
                "ip": r["ip"],
                "conn_type": r["conn_type"],
                "status": r["status"],
                "created_at": r["created_at"],
                "expires_in": max(0, int(r["expires_at"] - time.time())),
            }
            for r in self.approvals.values()
            if r["uid"] == uid and r["status"] == "pending"
        ]

    def cancel_approval(self, uid: int, session_key: str) -> Optional[dict]:
        self._prune_approvals()
        for rid, rec in list(self.approvals.items()):
            if rec["uid"] == uid and rec["session_key"] == session_key and rec["status"] == "pending":
                rec["status"] = "cancelled"
                return self.approvals.pop(rid, rec)
        return None

    def get_approval(self, rid: str) -> Optional[dict]:
        self._prune_approvals()
        return self.approvals.get(rid)

    def clear_approvals(self):
        self.approvals.clear()
        self.approved_sessions.clear()

    def running(self) -> bool:
        if self._native_rfb is not None and self._native_rfb.server is not None:
            return True
        return self.proc is not None and self.proc.returncode is None

    async def connect(self):
        return await asyncio.open_connection("127.0.0.1", self.port)

    def status(self) -> dict:
        self.sync_settings_from_db()
        self.check_idle_lock()
        return {
            "running": self.running(),
            "clients": self.refs,
            "crashed": self.crashed,
            "profile": self.profile,
            "view_only": self.view_only,
            "locked": self.locked,
            "idle_lock_min": self.idle_lock_min,
            "require_approval": self.require_approval,
            "trust_approved_devices": self.trust_approved_devices,
            "cursor_mode": self.cursor_mode,
            "shared": self.shared,
            "active_monitor": self.active_monitor,
            "webrtc_available": webrtc_available(),
        }

    async def _watch(self):
        p = self.proc
        if p is not None:
            await p.wait()
        if self.proc is p and not self.stopping:
            self.crashed = True

    def start_watch(self):
        if self.watch_h:
            self.watch_h.cancel()
        self.watch_h = asyncio.ensure_future(self._watch())

    async def make_pw(self) -> Path:
        self.pw = secrets.token_urlsafe(8)[:8]
        f = DATA_DIR / f"vnc-{self.name}.pass"
        await run_quiet(self.passbin, "-storepasswd", self.pw, str(f))
        if f.exists():
            os.chmod(f, 0o600)
        return f

    def acquire(self):
        self.refs += 1
        self.touch_activity()
        if self.stop_h:
            self.stop_h.cancel()
            self.stop_h = None

    def release(self):
        self.refs = max(0, self.refs - 1)
        if self.refs == 0:
            self.stop_h = asyncio.get_event_loop().call_later(
                self.idle, lambda: asyncio.ensure_future(self.stop())
            )

    async def stop(self):
        raise NotImplementedError


class Desktop(VncSession):
    name = "desktop"
    port = DESK_PORT
    idle = DESKTOP_IDLE
    passbin = "x11vnc"

    async def ensure(self):
        self.sync_settings_from_db()
        async with self.lock:
            if self.running():
                return None
            if not IS_LINUX:
                info = get_adapter().desktop_session_info()
                if not info.get("capture_supported"):
                    return info.get("guidance") or "Desktop session unavailable."
                self.pw = secrets.token_urlsafe(8)[:8]
                try:
                    srv = NativeRfbServer(self.pw, port=self.port)
                    await srv.start()
                    self._native_rfb = srv
                    self.crashed = False
                    self.locked = False
                    self.last_activity = time.time()
                    return None
                except OSError as e:
                    return f"Could not start native desktop RFB bridge: {e}"
            if not shutil.which("x11vnc"):
                return "x11vnc is not installed. Install it on the host (e.g. sudo apt install x11vnc)."
            if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" and not x_available():
                return "Wayland session detected: x11vnc capture needs an X11 session. Log out and select the X11 session at login (Terminal/Monitoring still work meanwhile)."
            if not x_available():
                return f"No desktop session found on {MAIN_DISPLAY}. Log in to the computer's desktop first."
            f = await self.make_pw()
            log = DATA_DIR / "x11vnc.log"
            xa = Path(XAUTH)
            has_xa = xa.is_file() and xa.stat().st_size > 0
            env = dict(os.environ, DISPLAY=MAIN_DISPLAY)
            env.pop("XAUTHORITY", None)
            if has_xa:
                env["XAUTHORITY"] = XAUTH
            cursor_args = ["-nocursor"] if self.cursor_mode == "none" else ["-cursor", self.cursor_mode]
            self.proc = await asyncio.create_subprocess_exec(
                "x11vnc",
                "-display", MAIN_DISPLAY,
                *(["-auth", XAUTH] if has_xa else []),
                "-rfbport", str(self.port),
                "-localhost",
                "-rfbauth", str(f),
                "-forever",
                *(["-shared"] if self.shared else []),
                "-noipv6",
                *cursor_args,
                "-nobell",
                "-repeat",
                "-xkb",
                "-o", str(log),
                env=env,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            if not await wait_port(self.port, self.proc, 12.0):
                msg = tail(log)
                if self.proc and self.proc.returncode is None:
                    self.proc.terminate()
                    try:
                        await asyncio.wait_for(self.proc.wait(), 4)
                    except asyncio.TimeoutError:
                        self.proc.kill()
                self.proc = None
                return (
                    "Could not start the desktop bridge. If your computer uses a Wayland session, "
                    "switch to an X11 session (on Linux Mint Cinnamon this is the default). " + msg
                )
            self.crashed = False
            self.locked = False
            self.last_activity = time.time()
            self.start_watch()
            return None

    async def stop(self):
        self.stopping = True
        try:
            if self._native_rfb is not None:
                try:
                    await self._native_rfb.stop()
                except Exception:
                    pass
                self._native_rfb = None
            if self.proc and self.proc.returncode is None:
                self.proc.terminate()
                try:
                    await asyncio.wait_for(self.proc.wait(), 4)
                except asyncio.TimeoutError:
                    self.proc.kill()
        finally:
            self.proc = None
            self.owner = None
            self.locked = False
            self.stopping = False


DESK = Desktop()
