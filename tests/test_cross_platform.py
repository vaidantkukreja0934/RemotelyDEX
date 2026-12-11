#!/usr/bin/env python3
"""Cross-platform adapter, NativeRfbServer, terminal, and installer regression tests."""
import asyncio
import os
import pathlib
import struct
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

os.environ.setdefault("RDX_OFFLINE_TEST", "1")
os.environ.setdefault("RDX_NATIVE_RFB_TEST", "1")
os.environ.setdefault("RDX_DRY_POWER", "1")

_tmp_data = tempfile.mkdtemp(prefix="rdx-xplat-test-")
os.environ["RDX_DATA"] = _tmp_data

from server.desktop import Desktop, RfbClientFilter
from server.os_adapters import PLATFORM_NAME, create_adapter
from server.rfb_native import NativeRfbServer, TestBackend, vnc_des_encrypt
from server.terminal import Term

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond), extra))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" ({extra})" if extra and not cond else ""))


async def run_tests():
    # 1. Platform adapter registry & data directories
    old_rdx_data = os.environ.pop("RDX_DATA", None)
    try:
        lx = create_adapter("linux")
        wn = create_adapter("windows")
        mc = create_adapter("macos")
        check("linux adapter name", lx.name == "linux")
        check("windows adapter name", wn.name == "windows")
        check("macos adapter name", mc.name == "macos")
        check("linux data_dir path", ".local" in str(lx.data_dir()) and "remotelydex" in str(lx.data_dir()))
        check("windows data_dir path", "RemotelyDEX" in str(wn.data_dir()))
        check("macos data_dir path", "Application Support" in str(mc.data_dir()) and "RemotelyDEX" in str(mc.data_dir()))
    finally:
        if old_rdx_data is not None:
            os.environ["RDX_DATA"] = old_rdx_data

    for ad in (lx, wn, mc):
        ds = ad.desktop_session_info()
        check(
            f"{ad.name} desktop_session_info structure",
            isinstance(ds, dict) and "type" in ds and "capture_supported" in ds and bool(ds.get("guidance")),
        )
        check(f"{ad.name} shortcut_suggestions non-empty", len(ad.shortcut_suggestions()) >= 4)
        svcs = await ad.service_visibility()
        check(f"{ad.name} service_visibility returns list", isinstance(svcs, list) and len(svcs) >= 3)
        check(f"{ad.name} default_shell non-empty", bool(ad.default_shell()))

    # 2. NativeRfbServer end-to-end RFB 3.8 + VNC Auth + FramebufferUpdate + Input
    backend = TestBackend(160, 120)
    empty_rejected = False
    try:
        NativeRfbServer("", port=0, backend=backend)
    except ValueError:
        empty_rejected = True
    check("NativeRfbServer rejects empty VNC password", empty_rejected)
    srv = NativeRfbServer("secret88", port=0, backend=backend)
    port = await srv.start()
    check("NativeRfbServer bound ephemeral port", port > 0)

    # 2a. Wrong password rejected
    r_bad, w_bad = await asyncio.open_connection("127.0.0.1", port)
    _ = await r_bad.readexactly(12)
    w_bad.write(b"RFB 003.008\n")
    await w_bad.drain()
    _ = await r_bad.readexactly(2)
    w_bad.write(b"\x02")
    await w_bad.drain()
    ch_bad = await r_bad.readexactly(16)
    w_bad.write(vnc_des_encrypt("wrongpwd", ch_bad))
    await w_bad.drain()
    auth_res_bad = struct.unpack(">I", await r_bad.readexactly(4))[0]
    check("NativeRfbServer rejects wrong VNC password", auth_res_bad == 1)
    w_bad.close()

    # 2b. Correct password + FramebufferUpdate + KeyEvent + PointerEvent + RfbClientFilter
    r, w = await asyncio.open_connection("127.0.0.1", port)
    ver = await r.readexactly(12)
    check("RFB server sends 003.008 banner", ver == b"RFB 003.008\n")
    w.write(b"RFB 003.008\n")
    await w.drain()
    sec_types = await r.readexactly(2)
    check("RFB server offers VNC Auth (2)", sec_types == b"\x01\x02")
    w.write(b"\x02")
    await w.drain()
    ch = await r.readexactly(16)
    w.write(vnc_des_encrypt("secret88", ch))
    await w.drain()
    auth_ok = struct.unpack(">I", await r.readexactly(4))[0]
    check("RFB VNC Auth succeeds with valid password", auth_ok == 0)

    w.write(b"\x01")  # ClientInit shared=1
    await w.drain()
    sinit = await r.readexactly(24)
    fw, fh = struct.unpack(">HH", sinit[:4])
    nlen = struct.unpack(">I", sinit[20:24])[0]
    sname = await r.readexactly(nlen)
    check("RFB ServerInit dimensions & name", fw == 160 and fh == 120 and b"RemotelyDEX" in sname)

    # SetEncodings (Zlib=6, Raw=0) + FramebufferUpdateRequest
    w.write(struct.pack(">BxHi", 2, 1, 6))
    w.write(struct.pack(">BBHHHH", 3, 0, 0, 0, 160, 120))
    await w.drain()
    fuh = await r.readexactly(4)
    rect_hdr = await r.readexactly(12)
    rx, ry, rw, rh, enc = struct.unpack(">HHHHi", rect_hdr)
    zlen = struct.unpack(">I", await r.readexactly(4))[0]
    zdata = await r.readexactly(zlen)
    check("RFB FramebufferUpdate Zlib frame received", fuh[0] == 0 and rw == 160 and rh == 120 and enc == 6 and len(zdata) > 0)

    # KeyEvent & PointerEvent
    w.write(struct.pack(">BBxxI", 4, 1, 0xFF0D))
    w.write(struct.pack(">BBHH", 5, 1, 42, 84))
    await w.drain()
    await asyncio.sleep(0.05)
    check(
        "RFB KeyEvent and PointerEvent reach backend",
        ("key", 0xFF0D, True) in backend.events and ("pointer", 1, 42, 84) in backend.events,
    )
    w.close()
    await srv.stop()

    # 3. Live Terminal session on current OS
    term = Term("t-xplat", "Shell", 80, 24, owner=1)
    await asyncio.sleep(0.2)
    term.write(b"echo rdx_xplat_term_ok\n")
    # Poll briefly: a cold ConPTY/pwsh start on a Windows CI runner can
    # take well over 0.35s to produce output. A dead spawn still fails
    # (after the poll budget) with the buffer tail as diagnostics.
    out = ""
    for _ in range(80):
        await asyncio.sleep(0.1)
        out = bytes(term.buf).decode("utf-8", errors="ignore")
        if "rdx_xplat_term_ok" in out:
            break
    check("Terminal session executes command on host OS", "rdx_xplat_term_ok" in out, out[-120:])
    term.resize(100, 30)
    info = term.info()
    check("Terminal info() valid", info["id"] == "t-xplat" and isinstance(info["alive"], bool))
    term.kill()
    await asyncio.sleep(0.1)

    # 4. Cross-platform installer & CI artifacts exist
    for rel in (
        "install.sh",
        "dist/install-remotelydex.sh",
        "dist/remotelydex-upgrade.sh",
        "dist/install-remotelydex.ps1",
        "dist/remotelydex-upgrade.ps1",
        "dist/install-remotelydex-macos.sh",
        "dist/remotelydex-macos-upgrade.sh",
        ".github/workflows/ci.yml",
        ".github/workflows/pages.yml",
    ):
        check(f"artifact present: {rel}", (ROOT / rel).is_file())


def test_cross_platform():
    asyncio.run(run_tests())
    failed = [name for name, ok, _ in RESULTS if not ok]
    assert not failed, f"{len(failed)} cross-platform checks failed: {failed}"


if __name__ == "__main__":
    test_cross_platform()
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print(f"\nSUMMARY ({PLATFORM_NAME}): {passed}/{len(RESULTS)} passed")
    sys.exit(0 if passed == len(RESULTS) else 1)
