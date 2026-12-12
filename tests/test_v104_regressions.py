#!/usr/bin/env python3
"""Focused v1.0.4 regression tests for wallpaper URLs, terminal tab numbering & persistence, instant mute, and live DOM patching."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TMP = tempfile.mkdtemp(prefix="rdx-v104-test-")
os.environ["RDX_DATA"] = TMP
os.environ["RDX_DRY_POWER"] = "0"
os.environ["RDX_OFFLINE_TEST"] = "1"

from fastapi.testclient import TestClient  # noqa: E402
from src.server import main as srv_main  # noqa: E402
from src.server import monitor as srv_mon  # noqa: E402
from src.server import terminal as srv_term  # noqa: E402
from src.server import config as srv_cfg
from src.server.config import VERSION  # noqa: E402


class TestV104Regressions(unittest.TestCase):
    def test_version_is_104(self):
        self.assertEqual(VERSION, "1.0.4")
        app_js = (ROOT / "src/web/assets/app.js").read_text()
        sw_js = (ROOT / "src/web/sw.js").read_text()
        relay_py = (ROOT / "src/relay/relay_server.py").read_text()
        inst_sh = (ROOT / "install.sh").read_text()
        self.assertIn("<span>Version</span><b>${esc(curVer)}</b>", app_js)
        self.assertIn("ui?.current_version || '1.0.4'", app_js)
        self.assertIn("rdx-shell-v104", sw_js)
        self.assertIn('"version": "1.0.4"', relay_py)
        self.assertIn("v1.0.4", inst_sh)

    def test_terminal_lowest_available_numbering(self):
        orig_terms = dict(srv_term.TERMS)
        try:
            srv_term.TERMS.clear()

            class DummyTerm:
                def __init__(self, tid, name, owner):
                    self.id = tid
                    self.name = name
                    self.owner = owner
                    self.alive = True

            self.assertEqual(srv_term.next_term_name(1, "bash"), "bash 1")
            srv_term.TERMS["a"] = DummyTerm("a", "bash 1", 1)
            self.assertEqual(srv_term.next_term_name(1, "bash"), "bash 2")
            srv_term.TERMS["b"] = DummyTerm("b", "bash 2", 1)
            self.assertEqual(srv_term.next_term_name(1, "bash"), "bash 3")
            srv_term.TERMS["c"] = DummyTerm("c", "bash 3", 1)

            # Close middle tab ("bash 2") -> next must be "bash 2", not "bash 4"
            srv_term.TERMS.pop("b")
            self.assertEqual(srv_term.next_term_name(1, "bash"), "bash 2")

            # Close first tab ("bash 1") -> next must be "bash 1"
            srv_term.TERMS.pop("a")
            self.assertEqual(srv_term.next_term_name(1, "bash"), "bash 1")

            # Other owner is independent
            self.assertEqual(srv_term.next_term_name(2, "bash"), "bash 1")

            # Close all -> back to "bash 1"
            srv_term.TERMS.clear()
            self.assertEqual(srv_term.next_term_name(1, "bash"), "bash 1")
        finally:
            srv_term.TERMS.clear()
            srv_term.TERMS.update(orig_terms)

    def test_frontend_wallpaper_and_terminal_persistence(self):
        app_js = (ROOT / "src/web/assets/app.js").read_text()
        app_css = (ROOT / "src/web/assets/app.css").read_text()

        # Wallpaper absolute URL resolution (prevents /assets/api/wallpaper 404 in WebKit CSS vars)
        self.assertIn("const wpApiUrl = v => new URL('api/wallpaper?v=' + encodeURIComponent(v), document.baseURI).href;", app_js)
        self.assertIn('f.style.setProperty(\'--wp\', `url("${wpUrl}")`)', app_js)
        self.assertIn('style="--c:url(&quot;${wpApiUrl(P.wpv)}&quot;)"', app_js)
        self.assertIn("_wpLoadingUrl !== wpUrl", app_js)
        self.assertIn("cv.toBlob(res, 'image/jpeg'", app_js)

        # Terminal multi-tab persistence (never re-open xterm on existing tab)
        self.assertIn("function disposeTermInst(tid)", app_js)
        self.assertIn("st.dataset.tid = targetTid", app_js)
        self.assertEqual(app_js.count("term.open("), 1, "Terminal.open() must only be called once per instance")
        self.assertNotIn("inst.term.open(", app_js)

        # Non-destructive live DOM patching & parallel refreshData
        self.assertIn("function patchLiveView(mainIn)", app_js)
        self.assertIn("if (patchLiveView(mainIn)) return;", app_js)
        self.assertIn("Promise.allSettled([", app_js)
        self.assertIn("contain:layout style", app_css)

        # PWA fullscreen fallback & WebAuthn challenge + payload fields
        self.assertNotIn("Fullscreen not supported here", app_js)
        self.assertIn("challenge: challengeStr", app_js)
        self.assertIn("attestationObject: attObj, clientDataJSON: clientData", app_js)
        self.assertIn("authenticatorData: authData, clientDataJSON: clientData, signature: sig", app_js)

    def test_mute_invalidates_audio_cache_immediately(self):
        srv_mon.invalidate_audio_cache()
        srv_mon._TTL_CACHE["audio_state"] = (1e12, {"available": True, "muted": False})

        class FakeAdapter:
            def __init__(self):
                self.muted = False

            async def toggle_mute(self):
                self.muted = not self.muted
                return True, ""

            async def audio_state(self):
                return {"available": True, "muted": self.muted}

        fake = FakeAdapter()
        real_adapter = srv_mon.get_adapter()
        srv_main.ensure_setup_secret()
        hdr = {"X-RDX": "1", "Origin": "http://127.0.0.1:8770"}
        with TestClient(srv_main.app, base_url="http://127.0.0.1:8770") as client:
            # Create setup user & sign in
            sec = srv_cfg.SECRET_FILE.read_text().strip()
            r = client.post(
                "/api/setup",
                headers=hdr,
                json={"setup_secret": sec, "display": "Tester", "username": "tester", "password": "TestPassword!123"},
            )
            self.assertEqual(r.status_code, 200, r.text)

            with patch.object(srv_main, "DRY_POWER", False), patch.object(real_adapter, "toggle_mute", fake.toggle_mute), patch.object(real_adapter, "audio_state", fake.audio_state):
                # Prime cache as unmuted
                srv_mon.invalidate_audio_cache()
                r_sys1 = client.get("/api/system?view=ov")
                self.assertEqual(r_sys1.status_code, 200)
                self.assertFalse(r_sys1.json()["audio"]["muted"])

                # Toggle mute -> must immediately return muted=True AND invalidate cache so /api/system sees muted=True
                r_mute = client.post("/api/action/mute", headers=hdr)
                self.assertEqual(r_mute.status_code, 200, r_mute.text)
                self.assertTrue(r_mute.json()["audio"]["muted"])

                r_sys2 = client.get("/api/system?view=ov")
                self.assertEqual(r_sys2.status_code, 200)
                self.assertTrue(r_sys2.json()["audio"]["muted"])

            # Verify wallpaper PUT + GET roundtrip
            png_1x1 = (
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00"
                b"\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
            )
            rw = client.put("/api/wallpaper", headers={**hdr, "Content-Type": "image/png"}, content=png_1x1)
            self.assertEqual(rw.status_code, 200, rw.text)
            self.assertTrue(rw.json()["v"])
            rg = client.get(f"/api/wallpaper?v={rw.json()['v']}")
            self.assertEqual(rg.status_code, 200)
            self.assertEqual(rg.content, png_1x1)
            self.assertEqual(rg.headers["content-type"], "image/png")


    def test_webauthn_expected_origin_preserves_proxy_port(self):
        class DummyReq:
            def __init__(self, headers):
                self.headers = headers
                self.url = type("U", (), {"scheme": "http"})()
                self.client = type("C", (), {"host": "127.0.0.1"})()

        req = DummyReq({
            "host": "vaidantkukrejapc.taila87b58.ts.net",
            "origin": "https://vaidantkukrejapc.taila87b58.ts.net:8443",
            "x-forwarded-proto": "https",
        })
        with patch.object(srv_main, "ALLOWED_HOSTS", ["vaidantkukrejapc.taila87b58.ts.net"]), patch.object(srv_main, "RP_ORIGIN", ""):
            self.assertEqual(
                srv_main._webauthn_expected_origin(req, "vaidantkukrejapc.taila87b58.ts.net"),
                "https://vaidantkukrejapc.taila87b58.ts.net:8443",
            )
        with patch.object(srv_main, "RP_ORIGIN", "https://vaidantkukrejapc.taila87b58.ts.net"):
            self.assertEqual(
                srv_main._webauthn_expected_origin(req, "vaidantkukrejapc.taila87b58.ts.net"),
                "https://vaidantkukrejapc.taila87b58.ts.net:8443",
            )
        evil = DummyReq({
            "host": "vaidantkukrejapc.taila87b58.ts.net",
            "origin": "https://evil.example:8443",
            "x-forwarded-proto": "https",
        })
        with patch.object(srv_main, "RP_ORIGIN", "https://vaidantkukrejapc.taila87b58.ts.net"):
            self.assertEqual(
                srv_main._webauthn_expected_origin(evil, "vaidantkukrejapc.taila87b58.ts.net"),
                "https://vaidantkukrejapc.taila87b58.ts.net",
            )
        funnel_req = DummyReq({
            "host": "vaidantkukrejapc.taila87b58.ts.net",
            "origin": "https://vaidantkukrejapc.taila87b58.ts.net",
            "x-forwarded-proto": "https",
        })
        with patch.object(srv_main, "RP_ORIGIN", "https://vaidantkukrejapc.taila87b58.ts.net:8443"):
            self.assertEqual(
                srv_main._webauthn_expected_origin(funnel_req, "vaidantkukrejapc.taila87b58.ts.net"),
                "https://vaidantkukrejapc.taila87b58.ts.net",
            )

    def test_mfa_login_preserves_credentials_and_single_submit(self):
        app_js = (ROOT / "src" / "web" / "assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("loginUser: '', loginPass: ''", app_js)
        self.assertIn("value=\"${esc(S.loginUser)}\"", app_js)
        self.assertIn("value=\"${esc(S.loginPass)}\"", app_js)
        self.assertIn("async function runAuthSubmit(a)", app_js)
        self.assertNotIn('type="submit" class="btn big" ${A(', app_js)

    def test_terminal_toolbar_and_touch_controls(self):
        app_js = (ROOT / "src" / "web" / "assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("tm-tools", app_js)
        self.assertIn("tmselect", app_js)
        self.assertIn("tmcopy", app_js)
        self.assertIn("tmfs", app_js)
        self.assertIn("bindTerminalStageUX", app_js)
        self.assertIn("_bindDirectTouch", app_js)
        self.assertIn("tmdisc", app_js)
        self.assertIn("allowTransparency: false", app_js)
        app_css = (ROOT / "src" / "web" / "assets" / "app.css").read_text(encoding="utf-8")
        self.assertIn(".ct .gp,.ct .gl,.ct .gc{-webkit-backdrop-filter:none;backdrop-filter:none}", app_css)
        self.assertIn("xterm-blk-full", app_css)


    def test_z_inapp_updater_semver_api_and_ui(self):
        # Semver helper checks
        self.assertTrue(srv_main._is_newer_version("1.0.5", "1.0.4"))
        self.assertTrue(srv_main._is_newer_version("v1.1.0", "1.0.4"))
        self.assertTrue(srv_main._is_newer_version("1.0.10", "1.0.4"))
        self.assertFalse(srv_main._is_newer_version("1.0.4", "1.0.4"))
        self.assertFalse(srv_main._is_newer_version("1.0.3", "1.0.4"))

        # Frontend UI hooks
        app_js = (ROOT / "src" / "web" / "assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("system/update-check", app_js)
        self.assertIn("system/update-status", app_js)
        self.assertIn("system/update", app_js)
        self.assertIn("Update now", app_js)
        self.assertIn("Check for updates", app_js)
        self.assertIn("upd-dot", app_js)

        srv_main._UPDATE_CACHE["ts"] = 0.0
        srv_main._UPDATE_CACHE["data"] = None
        srv_main.ensure_setup_secret()
        hdr = {"X-RDX": "1", "Origin": "http://127.0.0.1:8770"}
        with TestClient(srv_main.app, base_url="http://127.0.0.1:8770") as client:
            # Unauthenticated requests must be rejected
            self.assertEqual(client.get("/api/system/update-check").status_code, 401)
            self.assertEqual(client.get("/api/system/update-status").status_code, 401)
            self.assertEqual(client.post("/api/system/update", headers=hdr, json={}).status_code, 401)

            if srv_main.q("SELECT COUNT(*) c FROM users").fetchone()["c"] == 0:
                sec = srv_cfg.SECRET_FILE.read_text().strip()
                r = client.post(
                    "/api/setup",
                    headers=hdr,
                    json={"setup_secret": sec, "display": "Tester", "username": "tester", "password": "TestPassword!123"},
                )
                self.assertEqual(r.status_code, 200, r.text)
            else:
                r = client.post(
                    "/api/login",
                    headers=hdr,
                    json={"username": "tester", "password": "TestPassword!123"},
                )
                self.assertEqual(r.status_code, 200, r.text)

            with patch.object(srv_main, "_fetch_github_latest", return_value={
                "latest_version": "1.0.5",
                "release_url": "https://github.com/vaidantkukreja0934/RemotelyDEX/releases/tag/v1.0.5",
                "release_notes": "Bug fixes",
                "published_at": "2026-12-13T00:00:00Z",
                "source": "github_release",
            }):
                rc = client.get("/api/system/update-check?force=1")
                self.assertEqual(rc.status_code, 200)
                j = rc.json()
                self.assertTrue(j["ok"])
                self.assertTrue(j["update_available"])
                self.assertEqual(j["latest_version"], "1.0.5")

            with patch.object(srv_main, "_fetch_github_latest", side_effect=OSError("offline")):
                rf = client.get("/api/system/update-check?force=1")
                self.assertEqual(rf.status_code, 200)
                jf = rf.json()
                self.assertFalse(jf["ok"])
                self.assertFalse(jf["update_available"])

            # Dry-run update execution & status
            with patch.dict("os.environ", {"RDX_DRY_UPDATE": "1"}), patch.object(srv_main, "PLATFORM_NAME", "linux"), patch("os.name", "posix"):
                ru = client.post("/api/system/update", headers=hdr, json={"target_version": "1.0.5"})
                self.assertEqual(ru.status_code, 200, ru.text)
                ju = ru.json()
                self.assertTrue(ju["ok"])
                self.assertEqual(ju["status"]["state"], "completed")

                rs = client.get("/api/system/update-status")
                self.assertEqual(rs.status_code, 200)
                self.assertEqual(rs.json()["state"], "completed")
                self.assertIn("Dry-run update", rs.json()["log_tail"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
