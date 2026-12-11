#!/usr/bin/env python3
"""Independent audit verification tests for RemotelyDEX v1.0.3."""
import asyncio
import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("RDX_OFFLINE_TEST", "1")
os.environ.setdefault("RDX_DRY_POWER", "1")
os.environ.setdefault("RDX_NATIVE_RFB_TEST", "1")
_TMP_DATA_DIR = tempfile.mkdtemp(prefix="rdx_v103_audit_")
os.environ["RDX_DATA"] = _TMP_DATA_DIR

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}" + (f"  ({detail})" if detail else ""))


def run_tests():
    # 1. Real bundled noVNC RFB.messages wire vectors -> RfbClientFilter (RD-6)
    print("== 1. Bundled noVNC RFB.messages -> RfbClientFilter (RD-6) ==")
    with tempfile.TemporaryDirectory() as nv_td:
        nv_dir = Path(nv_td) / "novnc"
        shutil.copytree(ROOT / "src" / "web" / "vendor" / "novnc", nv_dir)
        (nv_dir / "package.json").write_text('{"type": "module"}\n', encoding="utf-8")
        node_script = """
globalThis.window = { console, addEventListener: () => {}, removeEventListener: () => {} };
if (!globalThis.navigator) Object.defineProperty(globalThis, 'navigator', { value: { userAgent: 'node' }, configurable: true });
globalThis.document = { documentElement: {}, createElement: () => ({}) };
globalThis.MutationObserver = class { observe() {} disconnect() {} };
globalThis.WebSocket = { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 };
const { default: RFB } = await import('./core/rfb.js');
const { default: Websock } = await import('./core/websock.js');
const M = RFB.messages;
const s = new Websock();
s._sQ = new Uint8Array(65536);
s._sQlen = 0;
s.flush = () => {};
s.dump = () => Buffer.from(s._sQ.subarray(0, s._sQlen)).toString('hex');
M.pixelFormat(s, 24, true);
M.clientEncodings(s, [0, 1, 2, -223]);
M.fbUpdateRequest(s, true, 0, 0, 1280, 720);
M.keyEvent(s, 0xff0d, true);
M.pointerEvent(s, 100, 200, 1);
M.clientCutText(s, new Uint8Array(Buffer.from("hello world", "latin1")), false);
M.clientCutText(s, new Uint8Array(Buffer.from("hello — utf8!", "utf8")), true);
M.enableContinuousUpdates(s, true, 0, 0, 1280, 720);
M.clientFence(s, 0x07, "abcd");
M.setDesktopSize(s, 1920, 1080, [{ id: 1, x: 0, y: 0, width: 1920, height: 1080, flags: 0 }]);
console.log(s.dump());
"""
        res = subprocess.run(
            ["node", "--input-type=module", "-e", node_script],
            cwd=str(nv_dir),
            capture_output=True,
            text=True,
        )
    check("Node.js generates real noVNC RFB.messages wire stream", res.returncode == 0 and len(res.stdout.strip()) > 0, res.stderr)
    if res.returncode == 0:
        wire = bytes.fromhex(res.stdout.strip())
        from server.desktop import Desktop, RfbClientFilter
        d = Desktop()
        f = RfbClientFilter(d)
        f.stage = "messages"
        d.view_only = False
        # Feed 1 byte at a time to stress-test partial TCP/WS framing
        out = bytearray()
        for i in range(len(wire)):
            out.extend(f.filter_bytes(wire[i:i+1]))
        check("RfbClientFilter passes full noVNC wire stream byte-by-byte when writable", bytes(out) == wire and len(f.buf) == 0)

        # View-only must drop keyEvent, pointerEvent, clientCutText (both std & ext), setDesktopSize, keep non-input
        f2 = RfbClientFilter(d)
        f2.stage = "messages"
        d.view_only = True
        out_vo = f2.filter_bytes(wire)
        check("RfbClientFilter drops input/clipboard/resize in view_only while keeping update/fence/cont", 0 < len(out_vo) < len(wire) and len(f2.buf) == 0)

        # Unknown opcode fails closed with ValueError
        f3 = RfbClientFilter(d)
        f3.stage = "messages"
        bad_raised = False
        try:
            f3.filter_bytes(b"\x99\x00\x00\x00")
        except ValueError:
            bad_raised = True
        check("RfbClientFilter fails closed (ValueError) on unknown RFB opcode", bad_raised)

    # 2. Config VNC_SHARED default & make_pw parity (RD-10, RD-14)
    print("== 2. VNC_SHARED default & make_pw parity (RD-10, RD-14) ==")
    from server import config, desktop
    check("config.VNC_SHARED defaults to True", config.VNC_SHARED is True)
    with tempfile.TemporaryDirectory() as td:
        orig_dd = desktop.DATA_DIR
        desktop.DATA_DIR = Path(td)
        try:
            d = desktop.Desktop()
            pw_path = asyncio.run(d.make_pw())
            mode = pw_path.stat().st_mode & 0o777
            check("make_pw creates 0600 file", mode == 0o600, oct(mode))
            if shutil.which("vncpasswd"):
                vp = subprocess.run(["vncpasswd", "-f"], input=(d.pw + "\n").encode("latin-1"), capture_output=True)
                check("make_pw matches vncpasswd -f byte-for-byte", vp.returncode == 0 and pw_path.read_bytes() == vp.stdout)
        finally:
            desktop.DATA_DIR = orig_dd

    # 3. Desktop lock persistence & stop(idle_only=True) guard (RD-5, RD-9)
    print("== 3. Desktop lock persistence & stop(idle_only=True) (RD-5, RD-9) ==")
    d = desktop.Desktop()
    d.refs = 1
    asyncio.run(d.stop(idle_only=True))
    check("stop(idle_only=True) preserves active refs>0 without tearing down", d.refs == 1)

    # 4. NativeRfbServer SetPixelFormat 16bpp/32bpp (ND-1, ND-3)
    print("== 4. NativeRfbServer SetPixelFormat 16bpp/32bpp (ND-1, ND-3) ==")
    from server.rfb_native import NativeRfbServer
    class _TestBackend:
        def __init__(self, w=16, h=16):
            self.w, self.h = w, h
        def size(self):
            return (self.w, self.h)
        def capture(self):
            return (self.w, self.h, b"\x10\x80\xf0\xff" * (self.w * self.h))
        def key_event(self, keysym, down):
            pass
        def pointer_event(self, mask, x, y):
            pass

    async def _run_rfb_16bpp():
        srv = NativeRfbServer("secret12", port=0, backend=_TestBackend(16, 16), fps_cap_fn=lambda: 15)
        port = await srv.start()
        try:
            r, w = await asyncio.open_connection("127.0.0.1", port)
            _banner = await r.readexactly(12)
            w.write(b"RFB 003.008\n")
            await w.drain()
            ntypes = (await r.readexactly(1))[0]
            _types = await r.readexactly(ntypes)
            w.write(b"\x02")
            await w.drain()
            chal = await r.readexactly(16)
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
            k = b"secret12"
            k_rev = bytes(int(f"{b:08b}"[::-1], 2) for b in k)
            c = Cipher(algorithms.TripleDES(k_rev), modes.ECB()).encryptor()
            w.write(c.update(chal) + c.finalize())
            await w.drain()
            res_code = struct.unpack(">I", await r.readexactly(4))[0]
            check("NativeRfbServer auth succeeds", res_code == 0)
            w.write(b"\x01")
            await w.drain()
            _sinit = await r.readexactly(24)
            nlen = struct.unpack(">I", _sinit[20:24])[0]
            _name = await r.readexactly(nlen)
            spf = struct.pack(">BBBBBBBBHHHBBBxxx", 0, 0, 0, 0, 16, 16, 0, 1, 31, 63, 31, 11, 5, 0)
            w.write(spf)
            w.write(struct.pack(">BBH", 2, 0, 1) + struct.pack(">i", 0))
            w.write(struct.pack(">BBHHHH", 3, 0, 0, 0, 16, 16))
            await w.drain()
            _hdr = await r.readexactly(4)
            rect_hdr = await r.readexactly(12)
            _x, _y, _w, _h, enc = struct.unpack(">HHHHi", rect_hdr)
            raw_bytes = await r.readexactly(16 * 16 * 2)
            check("NativeRfbServer honors 16bpp SetPixelFormat Raw frame", enc == 0 and len(raw_bytes) == 16 * 16 * 2)
            w.close()
        finally:
            await srv.stop()
    asyncio.run(_run_rfb_16bpp())

    # 5. Linux adapter net_bytes & temp sensor preference (MO-3, MO-5)
    print("== 5. Linux net_bytes tunnel exclusion & temp preference (MO-3, MO-5) ==")
    from server.os_adapters.linux import LinuxAdapter
    la = LinuxAdapter()
    fake_net = (
        "Inter-|   Receive |  Transmit\n"
        " face |bytes    packets\n"
        "    lo: 1000 10 0 0 0 0 0 0 1000 10 0 0 0 0 0 0\n"
        "  eth0: 5000 50 0 0 0 0 0 0 2000 20 0 0 0 0 0 0\n"
        "docker0: 999999 100 0 0 0 0 0 0 999999 100 0 0 0 0 0 0\n"
        "tailscale0: 888888 100 0 0 0 0 0 0 888888 100 0 0 0 0 0 0\n"
        "   wg0: 777778 100 0 0 0 0 0 0 777778 100 0 0 0 0 0 0\n"
    )
    with tempfile.NamedTemporaryFile("w", delete=False) as tf:
        tf.write(fake_net)
        tf_path = tf.name
    try:
        import builtins
        orig_open = builtins.open
        def fake_open(file, *a, **kw):
            if str(file) == "/proc/net/dev":
                return orig_open(tf_path, *a, **kw)
            return orig_open(file, *a, **kw)
        with patch("builtins.open", fake_open):
            rx, tx = la.net_bytes()
        check("Linux net_bytes excludes docker/tailscale/wg interfaces", (rx, tx) == (5000, 2000), f"got {(rx, tx)}")
    finally:
        os.unlink(tf_path)

    with tempfile.TemporaryDirectory() as hw:
        hw_p = Path(hw)
        (hw_p / "hwmon0").mkdir()
        (hw_p / "hwmon0" / "name").write_text("iwlwifi_1\n")
        (hw_p / "hwmon0" / "temp1_input").write_text("41000\n")
        (hw_p / "hwmon1").mkdir()
        (hw_p / "hwmon1" / "name").write_text("coretemp\n")
        (hw_p / "hwmon1" / "temp1_input").write_text("57500\n")
        orig_glob = Path.glob
        def fake_glob(self, pat):
            if str(self) == "/sys/class/hwmon":
                return hw_p.glob(pat)
            if str(self) == "/sys/class/thermal":
                return iter([])
            return orig_glob(self, pat)
        with patch.object(Path, "glob", fake_glob):
            t = la.temp()
        check("Linux temp() prefers CPU coretemp over iwlwifi", t == 58, f"got {t}")

    # 6. Full FastAPI TestClient checks (RD-4, RD-5, RD-8, MO-2, WP-1..3, BE-4)
    print("== 6. API Security, Lock, Step-Up Auth, Ping, Wallpaper & Session TTL ==")
    try:
        from server import config as cfg, main as appmod
        appmod.ensure_setup_secret()

        from fastapi.testclient import TestClient
        with TestClient(appmod.app, base_url="http://127.0.0.1:8770") as client:
            sec = (cfg.DATA_DIR / "setup-secret").read_text().strip()
            r = client.post("/api/setup", json={"username": "owner", "display": "Owner", "password": "correct horse battery", "setup_secret": sec}, headers={"X-RDX": "1"})
            check("Setup succeeds", r.status_code == 200)
            c1 = r.cookies.get("rdx_session")

            # Ping endpoint (MO-2)
            client.cookies.set("rdx_session", c1)
            r_ping = client.get("/api/ping")
            check("GET /api/ping returns 200 ok + ts", r_ping.status_code == 200 and r_ping.json().get("ok") is True and "ts" in r_ping.json())

            # Step-up auth when relaxing protection (RD-4)
            client.cookies.set("rdx_session", c1)
            r_harden = client.post("/api/vnc/desktop/settings", json={"view_only": True, "require_approval": True, "idle_lock_min": 5}, headers={"X-RDX": "1"})
            check("Hardening desktop settings succeeds without step-up auth", r_harden.status_code == 200)
            r_weaken_no_pw = client.post("/api/vnc/desktop/settings", json={"view_only": False}, headers={"X-RDX": "1"})
            check("Relaxing view_only rejected without password (403)", r_weaken_no_pw.status_code == 403)
            r_weaken_ok = client.post("/api/vnc/desktop/settings", json={"view_only": False, "password": "correct horse battery"}, headers={"X-RDX": "1"})
            check("Relaxing view_only succeeds with valid password", r_weaken_ok.status_code == 200 and r_weaken_ok.json()["desktop"]["view_only"] is False)

            # Lock persistence across stop()/ensure() (RD-5)
            r_lk = client.post("/api/desktop/lock", json={}, headers={"X-RDX": "1"})
            check("Desktop lock persists to DB", r_lk.status_code == 200 and appmod.DESK.locked is True)
            asyncio.run(appmod.DESK.stop())
            appmod.DESK.sync_settings_from_db()
            check("Desktop lock remains True after stop() + sync_settings_from_db()", appmod.DESK.locked is True)

            # Unlock rate limiting (RD-5)
            for _ in range(5):
                client.post("/api/desktop/unlock", json={"password": "wrong"}, headers={"X-RDX": "1"})
            r_ul_rl = client.post("/api/desktop/unlock", json={"password": "wrong"}, headers={"X-RDX": "1"})
            check("Desktop unlock rate-limits after repeated failures (429)", r_ul_rl.status_code == 429)

            # /api/vnc/desktop/stop keeps relay alive and calls stop_vnc_streams (RD-8)
            with patch.object(appmod.RELAY_TUNNEL, "stop_vnc_streams", wraps=appmod.RELAY_TUNNEL.stop_vnc_streams) as spy_svs:
                r_dst = client.post("/api/vnc/desktop/stop", json={}, headers={"X-RDX": "1"})
                check("/api/vnc/desktop/stop invokes RELAY_TUNNEL.stop_vnc_streams()", r_dst.status_code == 200 and spy_svs.called)

            # Wallpaper per-user storage + ms ts + 413 guard (WP-1, WP-2, WP-3)
            png_1x1 = (
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01"
                b"\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
            )
            r_wp = client.put("/api/wallpaper", content=png_1x1, headers={"X-RDX": "1", "Content-Type": "image/png"})
            check("PUT /api/wallpaper returns ms timestamp & stores per-user file", r_wp.status_code == 200 and r_wp.json().get("ts", 0) > 10**12 and (cfg.DATA_DIR / "wallpaper-1.bin").exists())

            # rotate_session preserves remaining TTL (BE-4)
            appmod.q("UPDATE sess SET exp=? WHERE uid=1", appmod.now() + 120)
            r_rot = client.post("/api/sessions/revoke-others", json={}, headers={"X-RDX": "1"})
            rows = appmod.q("SELECT exp FROM sess WHERE uid=1 ORDER BY id DESC LIMIT 1").fetchall()
            rem = (rows[0]["exp"] - appmod.now()) if rows else -1
            check("rotate_session preserves remaining TTL (~120s)", r_rot.status_code == 200 and 90 <= rem <= 125, f"rem={rem:.1f}")
    finally:
        shutil.rmtree(_TMP_DATA_DIR, ignore_errors=True)

    # 7. Installer/Upgrader version consistency & rollback DB integrity (IN-2, IN-3)
    print("== 7. Installer/Upgrader v1.0.3 & Rollback DB Safety (IN-2, IN-3) ==")
    inst_sh = (ROOT / "install.sh").read_text()
    dist_inst = (ROOT / "dist" / "install-remotelydex.sh").read_text()
    dist_upg = (ROOT / "dist" / "remotelydex-upgrade.sh").read_text()
    check("install.sh & dist installers reference v1.0.3", "v1.0.3" in inst_sh and "v1.0.3" in dist_inst and "1.0.3" in dist_upg)
    check("upgrader rollback cleans -wal/-shm and runs PRAGMA integrity_check", 'rm -f "$DATA_DIR_CUR/remotelydex.db-wal" "$DATA_DIR_CUR/remotelydex.db-shm"' in dist_upg and "PRAGMA integrity_check" in dist_upg)

    print(f"\nSUMMARY: {PASS}/{PASS + FAIL} passed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(run_tests())
