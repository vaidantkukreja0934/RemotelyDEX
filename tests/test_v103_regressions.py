#!/usr/bin/env python3
"""Focused v1.0.3 regression tests for Remote Desktop, live state sync, and wallpaper upload/rendering."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP_DATA = Path(tempfile.mkdtemp(prefix="rdx_v103_test_"))
os.environ["RDX_DATA"] = str(TMP_DATA)
os.environ["RDX_OFFLINE_TEST"] = "1"
os.environ["RDX_DRY_POWER"] = "0"
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from server import config, db, main  # noqa: E402
from server.os_adapters import get_adapter  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[PASS] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name}" + (f": {detail}" if detail else ""))


def run_tests():
    main.ensure_setup_secret()
    client = TestClient(main.app, base_url="http://127.0.0.1:8770")
    hdr = {"X-RDX": "1", "Origin": "http://127.0.0.1:8770"}

    # Setup owner account
    sec = config.SECRET_FILE.read_text().strip()
    r = client.post(
        "/api/setup",
        json={"setup_secret": sec, "display": "Owner", "username": "owner", "password": "StrongPassword!123"},
        headers=hdr,
    )
    check("setup owner account succeeds", r.status_code == 200)

    # 1. Wallpaper upload, persistence, MIME detection, validation, and deletion
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    jpeg_bytes = b"\xff\xd8\xff\xe0" + b"\x00" * 32
    webp_bytes = b"RIFF\x24\x00\x00\x00WEBP" + b"\x00" * 24

    # Raw PNG upload
    r = client.put("/api/wallpaper", content=png_bytes, headers=hdr)
    j = r.json()
    check("PUT /api/wallpaper PNG returns ok, v, and ts", r.status_code == 200 and j.get("ok") and j.get("v") and j.get("ts") and j.get("mime") == "image/png")
    r_get = client.get("/api/wallpaper")
    check("GET /api/wallpaper returns persisted PNG with image/png", r_get.status_code == 200 and r_get.content == png_bytes and r_get.headers.get("content-type", "").startswith("image/png"))

    # Multipart WebP upload
    r = client.put("/api/wallpaper", files={"file": ("wall.webp", webp_bytes, "image/webp")}, headers=hdr)
    j = r.json()
    check("PUT /api/wallpaper multipart WebP succeeds", r.status_code == 200 and j.get("mime") == "image/webp" and j.get("v"))
    r_get = client.get("/api/wallpaper")
    check("GET /api/wallpaper returns persisted WebP with image/webp", r_get.status_code == 200 and r_get.content == webp_bytes and r_get.headers.get("content-type", "").startswith("image/webp"))

    # Raw JPEG upload
    r = client.put("/api/wallpaper", content=jpeg_bytes, headers=hdr)
    check("PUT /api/wallpaper JPEG succeeds", r.status_code == 200 and r.json().get("mime") == "image/jpeg")

    # Invalid uploads rejected
    r_empty = client.put("/api/wallpaper", content=b"", headers=hdr)
    check("PUT /api/wallpaper empty rejected (400)", r_empty.status_code == 400)
    r_bad = client.put("/api/wallpaper", content=b"NOT_AN_IMAGE_12345", headers=hdr)
    check("PUT /api/wallpaper invalid bytes rejected (415)", r_bad.status_code == 415)
    r_big = client.put("/api/wallpaper", content=b"\xff\xd8\xff" + b"0" * 6_000_005, headers=hdr)
    check("PUT /api/wallpaper >6MB rejected (413)", r_big.status_code == 413)

    # Delete wallpaper
    r_del = client.delete("/api/wallpaper", headers=hdr)
    check("DELETE /api/wallpaper succeeds", r_del.status_code == 200)
    check("GET /api/wallpaper returns 404 after delete", client.get("/api/wallpaper").status_code == 404)

    # 2. Live UI state sync: /api/action/mute returns authoritative audio state & fails cleanly when unavailable
    adapter = get_adapter()
    orig_toggle = adapter.toggle_mute
    orig_audio = adapter.audio_state
    state_box = {"muted": False}

    async def fake_toggle_ok():
        state_box["muted"] = not state_box["muted"]
        return True, ""

    async def fake_audio_ok():
        return {"available": True, "muted": state_box["muted"], "volume": 65}

    adapter.toggle_mute = fake_toggle_ok
    adapter.audio_state = fake_audio_ok
    try:
        rm = client.post("/api/action/mute", headers=hdr)
        jm = rm.json()
        check("POST /api/action/mute returns authoritative muted=True", rm.status_code == 200 and jm.get("ok") and jm.get("audio", {}).get("muted") is True)
        rm2 = client.post("/api/action/mute", headers=hdr)
        jm2 = rm2.json()
        check("POST /api/action/mute second toggle returns muted=False", rm2.status_code == 200 and jm2.get("audio", {}).get("muted") is False)

        async def fake_toggle_fail():
            return False, "No audio sink"

        adapter.toggle_mute = fake_toggle_fail
        rm_fail = client.post("/api/action/mute", headers=hdr)
        check("Failed mute action returns 500 error (no false success)", rm_fail.status_code == 500)
    finally:
        adapter.toggle_mute = orig_toggle
        adapter.audio_state = orig_audio

    # 3. Remote Desktop settings & profile endpoints preserve session and return updated state
    r_prof = client.post("/api/vnc/desktop/profile", json={"profile": "high"}, headers=hdr)
    check("POST /api/vnc/desktop/profile updates profile", r_prof.status_code == 200 and r_prof.json().get("profile") == "high")
    r_vo = client.post("/api/vnc/desktop/settings", json={"view_only": True}, headers=hdr)
    check("POST /api/vnc/desktop/settings updates view_only", r_vo.status_code == 200 and r_vo.json().get("desktop", {}).get("view_only") is True)
    client.post("/api/vnc/desktop/settings", json={"view_only": False}, headers=hdr)

    # 4. Frontend regression invariants in app.js & app.css
    appjs = (ROOT / "src/web/assets/app.js").read_text(encoding="utf-8")
    appcss = (ROOT / "src/web/assets/app.css").read_text(encoding="utf-8")

    check("app.js does NOT block refreshData when mainIn has children", "if (!mainIn.querySelector('.empty,.boot,.spin') && mainIn.children.length > 0) return;" not in appjs)
    check("app.js uses monotonic _refreshSeq in refreshData", "_refreshSeq" in appjs and "syncQuickActions()" in appjs)
    check("app.js preserves #w-rd shell across render() (uses existingBd)", "existingBd" in appjs and "ensureBgLayers" in appjs)
    check("app.js RemoteDesk has syncToolbar(), destroy(), and _connT timeout", "syncToolbar()" in appjs and "destroy()" in appjs and "this._connT" in appjs)
    check("app.js rdpad/rdzoom/rdqual do not call destructive render()", "if (a === 'rdpad' && RD_INST) { P.pad = P.pad === 'pad' ? 'direct' : 'pad'; savePrefs(); RD_INST.pad.sync(); RD_INST.syncToolbar(); return; }" in appjs)
    check("app.js visibilitychange checks dead RFB socket", "deadSock" in appjs)
    check("app.js wpup uses immediate savePrefs(true) and _wpTok preload", "savePrefs(true)" in appjs and "_wpTok" in appjs)
    check("app.css removes transition: background-image on .wpi and uses .wpi.ready", "transition:background-image" not in appcss and ".wpi.ready{opacity:1}" in appcss)


    # 5. RfbClientFilter extended RFB framing (150, 248, 251, 255) & Desktop.stop lock
    import struct as _st
    from server.desktop import Desktop, RfbClientFilter
    d = Desktop()
    f = RfbClientFilter(d)
    f.stage = "messages"
    # EnableContinuousUpdates (10B) + ClientFence (9+2B) + SetDesktopSize (8+16B) + QEMUExtendedKeyEvent (12B)
    msg150 = b"\x96" + b"\x00" * 9
    msg248 = b"\xf8\x00\x00\x00" + _st.pack(">I", 0) + b"\x02ok"
    msg251 = b"\xfb\x00\x05\x00\x03\x00\x01\x00" + b"\x00" * 16
    msg255 = b"\xff\x00" + b"\x00" * 10
    d.view_only = False
    out_ok = f.filter_bytes(msg150 + msg248 + msg251 + msg255)
    check("RfbClientFilter passes extended RFB messages when writable", out_ok == msg150 + msg248 + msg251 + msg255)
    d.view_only = True
    out_blk = f.filter_bytes(msg150 + msg255 + msg248)
    check("RfbClientFilter drops QEMUExtendedKeyEvent (255) when view_only while preserving 150 & 248", out_blk == msg150 + msg248)

    print(f"\nSUMMARY: {PASS}/{PASS + FAIL} passed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(run_tests())
