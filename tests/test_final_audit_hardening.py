"""Final independent audit hardening tests & reproducible benchmarks for RemotelyDEX v1.0.3."""
import asyncio
import os
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}" + (f" ({detail})" if detail else ""))


def run_tests():
    global PASS, FAIL
    tmp_dir = Path(tempfile.mkdtemp(prefix="rdx-final-audit-"))
    os.environ["RDX_DATA"] = str(tmp_dir)
    os.environ["RDX_OFFLINE_TEST"] = "1"
    os.environ["RDX_DRY_POWER"] = "1"
    os.environ["RDX_NATIVE_RFB_TEST"] = "1"
    os.environ["RDX_VNC_START_TIMEOUT"] = "0.25"

    try:
        from fastapi.testclient import TestClient
        from server import config as cfg, main as appmod
        from server.rfb_native import NativeRfbServer
        from server.security import consume_ws_ticket, issue_ws_ticket

        cfg.DATA_DIR = tmp_dir
        cfg.DB_PATH = tmp_dir / "remotelydex.db"
        cfg.SECRET_FILE = tmp_dir / "setup-secret"
        appmod.DESK.start_timeout = 0.25

        appmod.ensure_setup_secret()
        with TestClient(appmod.app, base_url="http://127.0.0.1:8770") as client:
            sec = (cfg.DATA_DIR / "setup-secret").read_text().strip()
            r = client.post(
                "/api/setup",
                json={"username": "owner", "display": "Owner", "password": "correct horse battery", "setup_secret": sec},
                headers={"X-RDX": "1"},
            )
            check("Setup succeeds", r.status_code == 200)
            c1 = r.cookies.get("rdx")

            # Enable require_approval
            client.cookies.set("rdx", c1)
            r_set = client.post(
                "/api/vnc/desktop/settings",
                json={"require_approval": True, "trust_approved_devices": True},
                headers={"X-RDX": "1"},
            )
            check("Enable require_approval", r_set.status_code == 200)

            # Create two unapproved sessions: c2 and c3
            client.cookies.clear()
            r_l2 = client.post("/api/login", json={"username": "owner", "password": "correct horse battery"}, headers={"X-RDX": "1"})
            c2 = r_l2.cookies.get("rdx")
            client.cookies.clear()
            r_l3 = client.post("/api/login", json={"username": "owner", "password": "correct horse battery"}, headers={"X-RDX": "1"})
            c3 = r_l3.cookies.get("rdx")

            # 1. Approval security (N-2) & Notification deduplication (N-1)
            print("== 1. Approval Security & Notification Deduplication (N-1, N-2) ==")
            alert_spy = AsyncMock()
            with patch.object(appmod, "_send_alert", alert_spy):
                client.cookies.set("rdx", c2)
                for _ in range(5):
                    r_st = client.post("/api/vnc/desktop/start", json={}, headers={"X-RDX": "1"})
                rid = r_st.json().get("request_id", "")
                for _ in range(5):
                    r_poll = client.get(f"/api/vnc/desktop/approval/{rid}")
                ev_cnt = appmod.q("SELECT COUNT(*) c FROM events WHERE kind='security' AND msg LIKE '%approval requested%'").fetchone()["c"]
                check("Repeated polling sends only 1 alert & logs 1 event", alert_spy.call_count == 1 and ev_cnt == 1, f"alerts={alert_spy.call_count}, ev={ev_cnt}")
                check("Approval status poll endpoint returns pending", r_poll.status_code == 200 and r_poll.json().get("status") == "pending")

            # c3 (fresh untrusted session) tries to approve c2 even WITH password -> 403
            client.cookies.set("rdx", c3)
            r_untrusted = client.post(f"/api/desktop/approvals/{rid}/approve", json={"password": "correct horse battery"}, headers={"X-RDX": "1"})
            check("Untrusted second login cannot approve another session (403)", r_untrusted.status_code == 403)

            # c2 self-approval -> 403
            client.cookies.set("rdx", c2)
            r_self = client.post(f"/api/desktop/approvals/{rid}/approve", json={"password": "correct horse battery"}, headers={"X-RDX": "1"})
            check("Self-approval rejected (403)", r_self.status_code == 403)

            # c1 (trusted owner session) without password -> 403
            client.cookies.set("rdx", c1)
            r_nopw = client.post(f"/api/desktop/approvals/{rid}/approve", json={}, headers={"X-RDX": "1"})
            check("Trusted session approval without password rejected (403)", r_nopw.status_code == 403)

            # c1 (trusted owner session) with password -> 200
            r_ok = client.post(f"/api/desktop/approvals/{rid}/approve", json={"password": "correct horse battery"}, headers={"X-RDX": "1"})
            check("Trusted session approval with password succeeds (200)", r_ok.status_code == 200)

            # Replay same approval -> 409
            r_replay = client.post(f"/api/desktop/approvals/{rid}/approve", json={"password": "correct horse battery"}, headers={"X-RDX": "1"})
            check("Replaying resolved approval rejected (409)", r_replay.status_code == 409)

            # Expired approval -> 410
            client.cookies.set("rdx", c3)
            r_st3 = client.post("/api/vnc/desktop/start", json={}, headers={"X-RDX": "1"})
            rid3 = r_st3.json().get("request_id", "")
            appmod.DESK.approvals[rid3]["expires_at"] = time.time() - 5
            client.cookies.set("rdx", c1)
            r_exp = client.post(f"/api/desktop/approvals/{rid3}/approve", json={"password": "correct horse battery"}, headers={"X-RDX": "1"})
            check("Expired approval rejected (410)", r_exp.status_code == 410)

            # 2. Multi-viewer isolation (N-6) & Start timeout (N-5)
            print("== 2. Multi-Viewer Lifecycle & Start Timeout Cleanup (N-5, N-6) ==")
            appmod.DESK.require_approval = False
            appmod.q("UPDATE app_settings SET require_approval=0 WHERE id=1")
            with patch.object(appmod.DESK, "running", return_value=True), patch.object(appmod.DESK, "stop", AsyncMock()) as spy_stop:
                v1 = appmod.DESK.acquire_viewer(1, "s1")
                v2 = appmod.DESK.acquire_viewer(1, "s2")
                check("Two independent viewers tracked (refs=2)", appmod.DESK.refs == 2 and v1 != v2)
                appmod.DESK.release_viewer(v1)
                check("Disconnecting Viewer 1 leaves Viewer 2 active (refs=1)", appmod.DESK.refs == 1 and not spy_stop.called)
                appmod.DESK.release_viewer(v2)
                check("Disconnecting Viewer 2 drops refs to 0", appmod.DESK.refs == 0)

            async def test_start_timeout():
                appmod.DESK.viewers.clear()
                appmod.DESK.refs = 0
                stopped = False
                orig_stop = appmod.DESK.stop
                async def fake_stop(idle_only=False):
                    nonlocal stopped
                    if idle_only and appmod.DESK.refs == 0:
                        stopped = True
                with patch.object(appmod.DESK, "stop", side_effect=fake_stop):
                    appmod.DESK.arm_start_timeout(0.15)
                    await asyncio.sleep(0.25)
                return stopped

            check("Start timeout cleans up unattached desktop process", asyncio.run(test_start_timeout()))

            # 3. Lock state via /api/ping (RD-3)
            print("== 3. Lock State Sync via /api/ping (RD-3) ==")
            client.cookies.set("rdx", c1)
            client.post("/api/desktop/lock", json={}, headers={"X-RDX": "1"})
            p1 = client.get("/api/ping").json()
            client.post("/api/desktop/unlock", json={"password": "correct horse battery"}, headers={"X-RDX": "1"})
            p2 = client.get("/api/ping").json()
            check("/api/ping reflects live lock/unlock state", p1.get("desktop", {}).get("locked") is True and p2.get("desktop", {}).get("locked") is False)

            # 4. WebSocket Ticket Enforcement (BE-3)
            print("== 4. WebSocket Ticket Enforcement (BE-3) ==")
            t_valid = issue_ws_ticket(1, "vnc", session_id="s1", host="127.0.0.1:8770")
            check("Valid WS ticket accepted once", consume_ws_ticket(t_valid, 1, "vnc", session_id="s1", host="127.0.0.1:8770") is True)
            check("Replayed WS ticket rejected", consume_ws_ticket(t_valid, 1, "vnc", session_id="s1", host="127.0.0.1:8770") is False)
            t_scope = issue_ws_ticket(1, "term", session_id="s1", host="127.0.0.1:8770")
            check("Wrong-purpose WS ticket rejected", consume_ws_ticket(t_scope, 1, "vnc", session_id="s1", host="127.0.0.1:8770") is False)
            t_host = issue_ws_ticket(1, "vnc", session_id="s1", host="127.0.0.1:8770")
            check("Wrong-host WS ticket rejected", consume_ws_ticket(t_host, 1, "vnc", session_id="s1", host="evil.local:8770") is False)
            t_sess = issue_ws_ticket(1, "vnc", session_id="s1", host="127.0.0.1:8770")
            check("Wrong-session WS ticket rejected", consume_ws_ticket(t_sess, 1, "vnc", session_id="s2", host="127.0.0.1:8770") is False)
            t_exp = issue_ws_ticket(1, "vnc", session_id="s1", host="127.0.0.1:8770")
            from server import security as secmod
            secmod.WS_TICKETS[t_exp]["exp"] = time.time() - 1
            check("Expired WS ticket rejected", consume_ws_ticket(t_exp, 1, "vnc", session_id="s1", host="127.0.0.1:8770") is False)
            t_rev = issue_ws_ticket(1, "vnc", session_id="s1", host="127.0.0.1:8770")
            secmod.revoke_ws_tickets(session_id="s1")
            check("Revoked-session WS ticket rejected", consume_ws_ticket(t_rev, 1, "vnc", session_id="s1", host="127.0.0.1:8770") is False)

            # WebSocket endpoint rejects missing ticket
            try:
                with client.websocket_connect("/ws/vnc/desktop") as _:
                    check("ws_vnc rejects missing ticket", False)
            except Exception:
                check("ws_vnc rejects missing ticket", True)

            # 5. Streaming / Chunked Request-Body Size Limit (N-10)
            print("== 5. Streaming Request-Body Limit (N-10) ==")
            def gen_oversized():
                chunk = b"x" * 65536
                for _ in range(20):  # ~1.31 MB > 1 MB JSON API limit
                    yield chunk

            r_big = client.put("/api/prefs", content=gen_oversized(), headers={"X-RDX": "1", "Content-Type": "application/json"})
            check("Streaming >1 MB body to /api/prefs rejected with 413", r_big.status_code == 413, f"got {r_big.status_code}")

            # 6. Pixel Conversion Benchmark (N-3)
            print("== 6. Native Bridge Pixel Conversion Benchmark (N-3) ==")
            pf_novnc_32 = (32, 24, 0, 1, 255, 255, 255, 0, 8, 16)
            pf_16 = (16, 16, 0, 1, 31, 63, 31, 11, 5, 0)
            import platform as _plat
            print(f"  ENV: {_plat.platform()} | Python {_plat.python_version()} | CPUs={os.cpu_count()}")
            sample_bgra = bytes([0x11, 0x22, 0x33, 0xFF])
            conv_sample = NativeRfbServer._convert_bgra(sample_bgra, pf_novnc_32)
            check("32bpp noVNC BGRA->RGBA byte order exact", conv_sample[:3] == bytes([0x33, 0x22, 0x11]))
            conv_16 = NativeRfbServer._convert_bgra(sample_bgra, pf_16)
            exp_16 = (((0x33 * 31) // 255) << 11) | (((0x22 * 63) // 255) << 5) | ((0x11 * 31) // 255)
            check("16bpp RGB565 conversion exact", int.from_bytes(conv_16, "little") == exp_16)

            for label, w, h in [("1366x768", 1366, 768), ("1920x1080", 1920, 1080)]:
                raw = os.urandom(w * h * 4)
                for _ in range(2):
                    NativeRfbServer._convert_bgra(raw, pf_novnc_32)
                    NativeRfbServer._convert_bgra(raw, pf_16)
                t32 = []
                for _ in range(10):
                    t0 = time.perf_counter()
                    out32 = NativeRfbServer._convert_bgra(raw, pf_novnc_32)
                    t32.append((time.perf_counter() - t0) * 1000.0)
                t16 = []
                for _ in range(10):
                    t0 = time.perf_counter()
                    out16 = NativeRfbServer._convert_bgra(raw, pf_16)
                    t16.append((time.perf_counter() - t0) * 1000.0)
                s32, s16 = sorted(t32), sorted(t16)
                avg32, med32, p95_32 = statistics.mean(t32), statistics.median(t32), s32[min(len(s32) - 1, int(0.95 * len(s32)))]
                avg16, med16, p95_16 = statistics.mean(t16), statistics.median(t16), s16[min(len(s16) - 1, int(0.95 * len(s16)))]
                print(f"  BENCH {label} 32bpp (warmup=2, n=10): avg={avg32:.2f}ms median={med32:.2f}ms p95={p95_32:.2f}ms")
                print(f"  BENCH {label} 16bpp (warmup=2, n=10): avg={avg16:.2f}ms median={med16:.2f}ms p95={p95_16:.2f}ms")
                check(f"{label} 32bpp conversion < 50ms & valid size", avg32 < 50.0 and statistics.median(t32) < 50.0 and len(out32) == w * h * 4 and len(out16) == w * h * 2)

            # 7. /api/system non-blocking & demand tracking (N-4, N-9)
            print("== 7. Demand-Driven Monitoring & Resource Check (N-4, N-9) ==")
            t0 = time.perf_counter()
            r_sys = client.get("/api/system?view=ov")
            sys_ms = (time.perf_counter() - t0) * 1000.0
            print(f"  BENCH /api/system (sandbox): {sys_ms:.2f}ms")
            check("/api/system succeeds and marks demand", r_sys.status_code == 200 and appmod.SAMP.last_demand_ts > 0)

    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    print(f"\nSUMMARY: {PASS}/{PASS + FAIL} passed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(run_tests())
