"""Remote desktop VNC session manager, RFB input filter (view-only & idle lock), connection approval, and monitors."""
import asyncio
import os
import re
import secrets
import shutil
import signal
import struct
import time
from pathlib import Path
from typing import Dict, Optional

from .config import DATA_DIR, DESK_PORT, DESKTOP_IDLE, MAIN_DISPLAY, VNC_SHARED, XAUTH
from .db import now, q
from .monitor import run_quiet
from .os_adapters import IS_LINUX, get_adapter
from .rfb_native import NativeRfbServer, _TripleDES, Cipher, modes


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
    "low": {"label": "Low Bandwidth", "quality": 3, "compression": 7, "fps_cap": 15, "scope": "client_rfb+native_fps", "description": "Client RFB quality/compression (and 15 FPS cap on native bridge)"},
    "balanced": {"label": "Balanced", "quality": 6, "compression": 3, "fps_cap": 30, "scope": "client_rfb+native_fps", "description": "Client RFB quality/compression (and 30 FPS cap on native bridge)"},
    "high": {"label": "High Quality", "quality": 9, "compression": 0, "fps_cap": 60, "scope": "client_rfb+native_fps", "description": "Client RFB quality/compression (and 60 FPS cap on native bridge)"},
}

CURSOR_MODES = ("most", "arrow", "none")


MAX_RFB_PAYLOAD = 1_048_576


class RfbClientFilter:
    """Stateful RFB client-to-server frame filter enforcing host-side view-only and idle-lock.

    Parses RFB 3.8 handshake bytes, then strictly frames client-to-server messages:
      0: SetPixelFormat (20 bytes)
      2: SetEncodings (4 + 4*n bytes)
      3: FramebufferUpdateRequest (10 bytes)
      4: KeyEvent (8 bytes) -> dropped when input blocked
      5: PointerEvent (6 bytes) -> dropped when input blocked
      6: ClientCutText (8 + abs(int32 len) bytes) -> dropped when input blocked
      150: EnableContinuousUpdates (10 bytes)
      248: ClientFence (9 + uint8 len bytes)
      251: SetDesktopSize (8 + 16*numScreens bytes) -> dropped when input blocked
      255: QEMUClientMessage (sub=0 QEMUExtendedKeyEvent 12 bytes -> dropped when input blocked)
    Unknown or oversized messages raise ValueError so the caller closes the stream fail-closed.
    """

    def __init__(self, desk: "Desktop"):
        self.desk = desk
        self.buf = bytearray()
        self.stage = "version"  # version -> sec_choice -> vnc_auth -> client_init -> messages
        self.dropped_count = 0

    def filter_bytes(self, data: bytes) -> bytes:
        if not data:
            return b""
        if len(self.buf) + len(data) > MAX_RFB_PAYLOAD + 64:
            self.buf.clear()
            raise ValueError("RFB client buffer exceeded 1 MB limit")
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
                    if n_enc > 4096:
                        self.buf.clear()
                        raise ValueError("RFB SetEncodings count too large")
                    msg_len = 4 + 4 * n_enc
                elif mtype == 3:  # FramebufferUpdateRequest
                    msg_len = 10
                elif mtype == 4:  # KeyEvent
                    msg_len = 8
                    is_input = True
                elif mtype == 5:  # PointerEvent
                    msg_len = 6
                    is_input = True
                elif mtype == 6:  # ClientCutText (supports extended negative int32 length)
                    if len(self.buf) < 8:
                        break
                    raw_len = struct.unpack(">i", self.buf[4:8])[0]
                    txt_len = -raw_len if raw_len < 0 else raw_len
                    if txt_len > MAX_RFB_PAYLOAD:
                        self.buf.clear()
                        raise ValueError("RFB ClientCutText payload exceeds 1 MB limit")
                    msg_len = 8 + txt_len
                    is_input = True
                elif mtype == 150:  # EnableContinuousUpdates
                    msg_len = 10
                elif mtype == 248:  # ClientFence: 1B type + 3B pad + 4B flags + 1B len + payload
                    if len(self.buf) < 9:
                        break
                    flen = self.buf[8]
                    msg_len = 9 + flen
                elif mtype == 251:  # SetDesktopSize: 8B header + 16B * numScreens
                    if len(self.buf) < 8:
                        break
                    n_scr = self.buf[6]
                    if n_scr > 32:
                        self.buf.clear()
                        raise ValueError("RFB SetDesktopSize screen count too large")
                    msg_len = 8 + 16 * n_scr
                    is_input = True
                elif mtype == 255:  # QEMUClientMessage
                    if len(self.buf) < 2:
                        break
                    if self.buf[1] == 0:  # QEMUExtendedKeyEvent
                        msg_len = 12
                        is_input = True
                    else:
                        sub = self.buf[1]
                        self.buf.clear()
                        raise ValueError(f"Unsupported QEMU RFB submessage: {sub}")
                else:
                    self.buf.clear()
                    raise ValueError(f"Unknown RFB client message type: {mtype}")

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
        self.viewers: Dict[str, dict] = {}
        self.stop_h = None
        self.start_h = None
        self.start_timeout = float(os.environ.get("RDX_VNC_START_TIMEOUT", "30") or 30)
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
                if "desktop_locked" in row.keys():
                    self.locked = bool(row["desktop_locked"])
        except Exception:
            pass

    def touch_activity(self):
        self.last_activity = time.time()

    def check_idle_lock(self) -> bool:
        if self.idle_lock_min > 0 and self.running() and self.refs > 0 and not self.locked:
            if (time.time() - self.last_activity) >= self.idle_lock_min * 60:
                self.locked = True
                try:
                    q("UPDATE app_settings SET desktop_locked=1 WHERE id=1")
                except Exception:
                    pass
        return self.locked

    def is_input_blocked(self) -> bool:
        self.check_idle_lock()
        return self.view_only or self.locked

    def lock_desktop(self):
        self.locked = True
        try:
            q("UPDATE app_settings SET desktop_locked=1 WHERE id=1")
        except Exception:
            pass

    def unlock_desktop(self):
        self.locked = False
        self.last_activity = time.time()
        try:
            q("UPDATE app_settings SET desktop_locked=0 WHERE id=1")
        except Exception:
            pass

    def _prune_approvals(self):
        t = time.time()
        for k, v in list(self.approvals.items()):
            if v["expires_at"] < t and v["status"] == "pending":
                v["status"] = "expired"
            if v["expires_at"] + 300 < t:
                self.approvals.pop(k, None)
        if len(self.approvals) > 100:
            by_age = sorted(self.approvals.items(), key=lambda kv: kv[1].get("created_at", 0))
            for k, v in by_age[:len(self.approvals) - 100]:
                if v.get("status") != "pending":
                    self.approvals.pop(k, None)
        for k, exp in list(self.approved_sessions.items()):
            if exp < t:
                self.approved_sessions.pop(k, None)

    def is_connection_approved(self, uid: int, session_key: str, trusted_id: Optional[str] = None) -> bool:
        self.sync_settings_from_db()
        if not self.require_approval:
            return True
        if self.trust_approved_devices and trusted_id:
            row = q("SELECT id FROM trusted_devices WHERE id=? AND uid=? AND revoked=0 AND COALESCE(approved,1)=1", trusted_id, uid).fetchone()
            if row:
                return True
        self._prune_approvals()
        exp = self.approved_sessions.get(f"{uid}:{session_key}", 0)
        return exp > time.time()

    def request_approval(self, uid: int, session_key: str, device_label: str, ip: str, conn_type: str):
        """Return (record, is_new). Reuses an existing pending request for the same session without re-notifying."""
        self._prune_approvals()
        for req in self.approvals.values():
            if req["uid"] == uid and req["session_key"] == session_key and req["status"] == "pending":
                return req, False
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
        return rec, True

    def resolve_approval(
        self,
        rid: str,
        uid: int,
        approve: bool,
        approver_session_key: Optional[str] = None,
        approver_trusted_id: Optional[str] = None,
    ) -> Optional[dict]:
        self._prune_approvals()
        rec = self.approvals.get(rid)
        if not rec or rec["uid"] != uid:
            return None
        if rec["status"] == "expired" or rec["expires_at"] < time.time():
            rec["status"] = "expired"
            return {"error": "expired", "status": "expired", "id": rec["id"]}
        if rec["status"] != "pending":
            return {"error": "already_resolved", "status": rec["status"], "id": rec["id"]}
        if rec["expires_at"] < time.time():
            rec["status"] = "expired"
            return {"error": "expired", "status": "expired", "id": rec["id"]}
        if approve:
            if not approver_session_key or rec["session_key"] == approver_session_key:
                return {"error": "self_approval_forbidden", "id": rec["id"]}
            if self.require_approval and not self.is_connection_approved(uid, approver_session_key, approver_trusted_id):
                return {"error": "approver_not_trusted", "id": rec["id"]}
        rec["status"] = "approved" if approve else "rejected"
        rec["resolved_by"] = approver_session_key or ""
        rec["resolved_at"] = int(time.time())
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
        fixed = bytes([23, 82, 107, 6, 35, 78, 88, 7])
        k_rev = bytes(int(f"{b:08b}"[::-1], 2) for b in fixed)
        pt = self.pw.encode("latin-1", errors="ignore")[:8].ljust(8, b"\x00")
        enc = Cipher(_TripleDES(k_rev * 3), modes.ECB()).encryptor()
        obf = enc.update(pt) + enc.finalize()
        tmp = DATA_DIR / f".vnc-{self.name}.pass.{secrets.token_hex(4)}"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, obf)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.chmod(tmp, 0o600)
        os.replace(tmp, f)
        os.chmod(f, 0o600)
        return f

    def cancel_idle_stop(self):
        if self.stop_h:
            self.stop_h.cancel()
            self.stop_h = None

    def cancel_start_timeout(self):
        if self.start_h:
            self.start_h.cancel()
            self.start_h = None

    def arm_start_timeout(self, timeout: Optional[float] = None):
        self.cancel_start_timeout()
        if self.refs > 0:
            return
        t_out = self.start_timeout if timeout is None else float(timeout)
        if t_out <= 0:
            return
        try:
            loop = asyncio.get_running_loop()
            self.start_h = loop.call_later(
                t_out, lambda: asyncio.ensure_future(self.stop(idle_only=True))
            )
        except RuntimeError:
            pass

    def acquire_viewer(self, uid: int, session_id: str) -> str:
        vid = secrets.token_hex(8)
        self.viewers[vid] = {"uid": int(uid), "session_id": str(session_id), "connected_at": time.time()}
        self.refs = len(self.viewers)
        self.touch_activity()
        self.cancel_idle_stop()
        self.cancel_start_timeout()
        return vid

    def release_viewer(self, vid: Optional[str]) -> int:
        if vid and vid in self.viewers:
            self.viewers.pop(vid, None)
            self.refs = len(self.viewers)
        else:
            self.refs = max(0, self.refs - 1)
        if self.refs == 0:
            self.cancel_idle_stop()
            try:
                loop = asyncio.get_running_loop()
                self.stop_h = loop.call_later(
                    self.idle, lambda: asyncio.ensure_future(self.stop(idle_only=True))
                )
            except RuntimeError:
                pass
        return self.refs

    def session_viewer_count(self, session_id: str) -> int:
        return sum(1 for v in self.viewers.values() if v.get("session_id") == str(session_id))

    def acquire(self):
        self.refs += 1
        self.touch_activity()
        self.cancel_idle_stop()
        self.cancel_start_timeout()

    def release(self):
        self.release_viewer(None)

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
                    srv = NativeRfbServer(self.pw, port=self.port, fps_cap_fn=lambda: QUALITY_PROFILES.get(self.profile, QUALITY_PROFILES["balanced"])["fps_cap"])
                    await srv.start()
                    self._native_rfb = srv
                    self.crashed = False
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
            self._reconcile_stale_pid()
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
                start_new_session=True,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                (DATA_DIR / "vnc-desktop.pid").write_text(str(self.proc.pid))
            except Exception:
                pass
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
            self.last_activity = time.time()
            self.start_watch()
            return None

    def _pid_file(self) -> Path:
        return DATA_DIR / "vnc-desktop.pid"

    def _reconcile_stale_pid(self):
        pf = self._pid_file()
        if not pf.exists():
            return
        try:
            pid = int(pf.read_text().strip())
        except Exception:
            pf.unlink(missing_ok=True)
            return
        if pid <= 1 or (self.proc and self.proc.pid == pid):
            return
        try:
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode(errors="ignore")
            if "x11vnc" in cmdline and str(self.port) in cmdline:
                try:
                    os.killpg(os.getpgid(pid), signal.SIGTERM)
                except Exception:
                    os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
        pf.unlink(missing_ok=True)

    async def stop(self, idle_only: bool = False):
        async with self.lock:
            if idle_only and self.refs > 0:
                return
            self.cancel_start_timeout()
            self.stopping = True
            try:
                if self._native_rfb is not None:
                    try:
                        await self._native_rfb.stop()
                    except Exception:
                        pass
                    self._native_rfb = None
                if self.proc and self.proc.returncode is None:
                    try:
                        os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
                    except Exception:
                        self.proc.terminate()
                    try:
                        await asyncio.wait_for(self.proc.wait(), 4)
                    except asyncio.TimeoutError:
                        try:
                            os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                        except Exception:
                            self.proc.kill()
            finally:
                self.proc = None
                self.owner = None
                self.stopping = False
                try:
                    self._pid_file().unlink(missing_ok=True)
                except Exception:
                    pass


DESK = Desktop()
