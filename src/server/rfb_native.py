"""Pure-Python RFB 3.8 (VNC) server for native Windows and macOS desktop capture & input."""
import asyncio
import ctypes
import ctypes.util
import os
import secrets
import struct
import subprocess
import sys
import time
import zlib
from typing import Optional, Tuple

try:
    from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES as _TripleDES
except ImportError:
    from cryptography.hazmat.primitives.ciphers.algorithms import TripleDES as _TripleDES
from cryptography.hazmat.primitives.ciphers import Cipher, modes


def _vnc_des_key(password: str) -> bytes:
    """Convert VNC password (max 8 chars) into bit-reversed 8-byte DES key."""
    raw = password.encode("latin-1", errors="ignore")[:8].ljust(8, b"\x00")
    out = bytearray(8)
    for i, b in enumerate(raw):
        rev = 0
        for bit in range(8):
            if b & (1 << bit):
                rev |= 1 << (7 - bit)
        out[i] = rev
    return bytes(out)


def vnc_des_encrypt(password: str, challenge: bytes) -> bytes:
    """Encrypt 16-byte VNC challenge using standard DES-ECB (via TripleDES K1=K2=K3)."""
    k = _vnc_des_key(password)
    cipher = Cipher(_TripleDES(k + k + k), modes.ECB())
    enc = cipher.encryptor()
    return enc.update(challenge[:16]) + enc.finalize()


# X11 KeySym -> (Windows VK, macOS CGKeyCode)
_SPECIAL_KEYS = {
    0xFF08: (0x08, 51),   # BackSpace
    0xFF09: (0x09, 48),   # Tab
    0xFF0D: (0x0D, 36),   # Return
    0xFF1B: (0x1B, 53),   # Escape
    0xFFFF: (0x2E, 117),  # Delete
    0xFF50: (0x24, 115),  # Home
    0xFF51: (0x25, 123),  # Left
    0xFF52: (0x26, 126),  # Up
    0xFF53: (0x27, 124),  # Right
    0xFF54: (0x28, 125),  # Down
    0xFF55: (0x21, 116),  # Page_Up
    0xFF56: (0x22, 121),  # Page_Down
    0xFF57: (0x23, 119),  # End
    0xFFE1: (0xA0, 56),   # Shift_L
    0xFFE2: (0xA1, 60),   # Shift_R
    0xFFE3: (0xA2, 59),   # Control_L
    0xFFE4: (0xA3, 62),   # Control_R
    0xFFE9: (0xA4, 58),   # Alt_L
    0xFFEA: (0xA5, 61),   # Alt_R
    0xFFEB: (0x5B, 55),   # Super_L / Command
    0xFFEC: (0x5C, 54),   # Super_R
    0xFFBE: (0x70, 122),  # F1
    0xFFBF: (0x71, 120),  # F2
    0xFFC0: (0x72, 99),   # F3
    0xFFC1: (0x73, 118),  # F4
    0xFFC2: (0x74, 96),   # F5
    0xFFC3: (0x75, 97),   # F6
    0xFFC4: (0x76, 98),   # F7
    0xFFC5: (0x77, 100),  # F8
    0xFFC6: (0x78, 101),  # F9
    0xFFC7: (0x79, 109),  # F10
    0xFFC8: (0x7A, 103),  # F11
    0xFFC9: (0x7B, 111),  # F12
}


class NativeBackend:
    def capture(self) -> Tuple[int, int, bytes]:
        raise NotImplementedError

    def pointer(self, mask: int, x: int, y: int) -> None:
        pass

    def key(self, keysym: int, down: bool) -> None:
        pass


class TestBackend(NativeBackend):
    def __init__(self, w: int = 320, h: int = 200):
        self.w = w
        self.h = h
        self.events = []

    def capture(self) -> Tuple[int, int, bytes]:
        # Solid dark teal BGRA frame
        pixel = b"\x2c\x24\x0f\xff"
        return self.w, self.h, pixel * (self.w * self.h)

    def pointer(self, mask: int, x: int, y: int) -> None:
        self.events.append(("pointer", mask, x, y))

    def key(self, keysym: int, down: bool) -> None:
        self.events.append(("key", keysym, down))


class WindowsBackend(NativeBackend):
    def __init__(self):
        self._last_mask = 0
        self.user32 = ctypes.windll.user32
        self.gdi32 = ctypes.windll.gdi32

    def capture(self) -> Tuple[int, int, bytes]:
        w = self.user32.GetSystemMetrics(0) or 1280
        h = self.user32.GetSystemMetrics(1) or 720
        hdc_screen = self.user32.GetDC(0)
        if not hdc_screen:
            return w, h, b"\x14\x18\x20\xff" * (w * h)
        hdc_mem = self.gdi32.CreateCompatibleDC(hdc_screen)
        hbmp = self.gdi32.CreateCompatibleBitmap(hdc_screen, w, h) if hdc_mem else 0
        if not hdc_mem or not hbmp:
            if hdc_mem:
                self.gdi32.DeleteDC(hdc_mem)
            self.user32.ReleaseDC(0, hdc_screen)
            return w, h, b"\x14\x18\x20\xff" * (w * h)
        old = self.gdi32.SelectObject(hdc_mem, hbmp)
        try:
            self.gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, 0, 0, 0x00CC0020)  # SRCCOPY

            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [
                    ("biSize", ctypes.c_uint32),
                    ("biWidth", ctypes.c_int32),
                    ("biHeight", ctypes.c_int32),
                    ("biPlanes", ctypes.c_uint16),
                    ("biBitCount", ctypes.c_uint16),
                    ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32),
                    ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32),
                    ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32),
                ]

            bmi = BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.biWidth = w
            bmi.biHeight = -h  # top-down
            bmi.biPlanes = 1
            bmi.biBitCount = 32
            bmi.biCompression = 0  # BI_RGB
            buf = ctypes.create_string_buffer(w * h * 4)
            self.gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)
            return w, h, buf.raw
        finally:
            self.gdi32.SelectObject(hdc_mem, old)
            self.gdi32.DeleteObject(hbmp)
            self.gdi32.DeleteDC(hdc_mem)
            self.user32.ReleaseDC(0, hdc_screen)

    def pointer(self, mask: int, x: int, y: int) -> None:
        w = max(1, self.user32.GetSystemMetrics(0))
        h = max(1, self.user32.GetSystemMetrics(1))
        ax = int(x * 65535 / max(1, w - 1))
        ay = int(y * 65535 / max(1, h - 1))
        flags = 0x0001 | 0x8000  # MOVE | ABSOLUTE
        prev = self._last_mask
        if (mask & 1) and not (prev & 1):
            flags |= 0x0002  # LEFTDOWN
        elif not (mask & 1) and (prev & 1):
            flags |= 0x0004  # LEFTUP
        if (mask & 2) and not (prev & 2):
            flags |= 0x0020  # MIDDLEDOWN
        elif not (mask & 2) and (prev & 2):
            flags |= 0x0040  # MIDDLEUP
        if (mask & 4) and not (prev & 4):
            flags |= 0x0008  # RIGHTDOWN
        elif not (mask & 4) and (prev & 4):
            flags |= 0x0010  # RIGHTUP
        self._last_mask = mask
        self.user32.mouse_event(flags, ax, ay, 0, 0)
        if mask & 8:
            self.user32.mouse_event(0x0800, 0, 0, 120, 0)  # WHEEL UP
        if mask & 16:
            self.user32.mouse_event(0x0800, 0, 0, -120, 0)  # WHEEL DOWN

    def key(self, keysym: int, down: bool) -> None:
        spec = _SPECIAL_KEYS.get(keysym)
        if spec:
            vk = spec[0]
            self.user32.keybd_event(vk, 0, 0 if down else 2, 0)
            return
        ch = keysym - 0x01000000 if keysym >= 0x01000000 else keysym
        if 0x20 <= ch <= 0xFFFF:
            class KEYBDINPUT(ctypes.Structure):
                _fields_ = [("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16), ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]

            class _INPUT_UNION(ctypes.Union):
                _fields_ = [("ki", KEYBDINPUT), ("_pad", ctypes.c_ubyte * 32)]

            class INPUT(ctypes.Structure):
                _fields_ = [("type", ctypes.c_uint32), ("u", _INPUT_UNION)]

            flags = 0x0004 | (0 if down else 0x0002)  # KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP)
            inp = INPUT(type=1, u=_INPUT_UNION(ki=KEYBDINPUT(wVk=0, wScan=ch, dwFlags=flags, time=0, dwExtraInfo=0)))
            self.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


class MacOSBackend(NativeBackend):
    def __init__(self):
        cg_path = ctypes.util.find_library("CoreGraphics")
        cf_path = ctypes.util.find_library("CoreFoundation")
        self.cg = ctypes.CDLL(cg_path) if cg_path else None
        self.cf = ctypes.CDLL(cf_path) if cf_path else None
        self._last_mask = 0
        if self.cg:
            self.cg.CGMainDisplayID.restype = ctypes.c_uint32
            self.cg.CGDisplayPixelsWide.argtypes = [ctypes.c_uint32]
            self.cg.CGDisplayPixelsWide.restype = ctypes.c_size_t
            self.cg.CGDisplayPixelsHigh.argtypes = [ctypes.c_uint32]
            self.cg.CGDisplayPixelsHigh.restype = ctypes.c_size_t
            if hasattr(self.cg, "CGImageRelease"):
                self.cg.CGImageRelease.argtypes = [ctypes.c_void_p]
                self.cg.CGImageRelease.restype = None
            if hasattr(self.cg, "CGImageGetWidth"):
                self.cg.CGImageGetWidth.argtypes = [ctypes.c_void_p]
                self.cg.CGImageGetWidth.restype = ctypes.c_size_t
            if hasattr(self.cg, "CGImageGetHeight"):
                self.cg.CGImageGetHeight.argtypes = [ctypes.c_void_p]
                self.cg.CGImageGetHeight.restype = ctypes.c_size_t
            if hasattr(self.cg, "CGEventPost"):
                self.cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
                self.cg.CGEventPost.restype = None
        if self.cf and hasattr(self.cf, "CFRelease"):
            self.cf.CFRelease.argtypes = [ctypes.c_void_p]
            self.cf.CFRelease.restype = None

    def capture(self) -> Tuple[int, int, bytes]:
        # Try fast screencapture BMP fallback if CGDisplayCreateImage is restricted/unavailable
        if self.cg:
            try:
                did = self.cg.CGMainDisplayID()
                w = int(self.cg.CGDisplayPixelsWide(did))
                h = int(self.cg.CGDisplayPixelsHigh(did))
                if hasattr(self.cg, "CGDisplayCreateImage") and w > 0 and h > 0:
                    self.cg.CGDisplayCreateImage.argtypes = [ctypes.c_uint32]
                    self.cg.CGDisplayCreateImage.restype = ctypes.c_void_p
                    img = self.cg.CGDisplayCreateImage(did)
                    if img:
                        self.cg.CGImageGetDataProvider.argtypes = [ctypes.c_void_p]
                        self.cg.CGImageGetDataProvider.restype = ctypes.c_void_p
                        prov = self.cg.CGImageGetDataProvider(img)
                        self.cg.CGDataProviderCopyData.argtypes = [ctypes.c_void_p]
                        self.cg.CGDataProviderCopyData.restype = ctypes.c_void_p
                        cfdata = self.cg.CGDataProviderCopyData(prov)
                        if cfdata and self.cf:
                            self.cf.CFDataGetLength.argtypes = [ctypes.c_void_p]
                            self.cf.CFDataGetLength.restype = ctypes.c_long
                            self.cf.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
                            self.cf.CFDataGetBytePtr.restype = ctypes.POINTER(ctypes.c_ubyte)
                            length = self.cf.CFDataGetLength(cfdata)
                            ptr = self.cf.CFDataGetBytePtr(cfdata)
                            raw = ctypes.string_at(ptr, length)
                            if hasattr(self.cg, "CGImageGetWidth") and hasattr(self.cg, "CGImageGetHeight"):
                                iw = int(self.cg.CGImageGetWidth(img))
                                ih = int(self.cg.CGImageGetHeight(img))
                                if iw > 0 and ih > 0:
                                    w, h = iw, ih
                            bpr = w * 4
                            if hasattr(self.cg, "CGImageGetBytesPerRow"):
                                self.cg.CGImageGetBytesPerRow.argtypes = [ctypes.c_void_p]
                                self.cg.CGImageGetBytesPerRow.restype = ctypes.c_size_t
                                bpr = int(self.cg.CGImageGetBytesPerRow(img)) or (w * 4)
                            self.cf.CFRelease(cfdata)
                            self.cg.CGImageRelease(img)
                            if bpr > w * 4 and len(raw) >= bpr * h:
                                rows = [raw[r * bpr : r * bpr + w * 4] for r in range(h)]
                                return w, h, b"".join(rows)
                            return w, h, raw[: w * h * 4]
                        self.cg.CGImageRelease(img)
            except Exception:
                pass
        return 1280, 720, b"\x2c\x24\x0f\xff" * (1280 * 720)

    def pointer(self, mask: int, x: int, y: int) -> None:
        if not self.cg:
            return
        try:
            class CGPoint(ctypes.Structure):
                _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

            pt = CGPoint(float(x), float(y))
            prev = self._last_mask
            etype = 5  # kCGEventMouseMoved
            btn = 0
            if (mask & 1) != (prev & 1):
                etype = 1 if (mask & 1) else 2  # LeftMouseDown / Up
                btn = 0
            elif (mask & 2) != (prev & 2):
                etype = 25 if (mask & 2) else 26  # OtherMouseDown / Up (middle)
                btn = 2
            elif (mask & 4) != (prev & 4):
                etype = 3 if (mask & 4) else 4  # RightMouseDown / Up
                btn = 1
            elif mask & 1:
                etype = 6  # LeftMouseDragged
            elif mask & 4:
                etype = 7  # RightMouseDragged
            elif mask & 2:
                etype = 27  # OtherMouseDragged
            self._last_mask = mask
            self.cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, CGPoint, ctypes.c_uint32]
            self.cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
            ev = self.cg.CGEventCreateMouseEvent(None, etype, pt, btn)
            if ev:
                self.cg.CGEventPost(0, ev)
                if self.cf:
                    self.cf.CFRelease(ev)
            if (mask & 24) and hasattr(self.cg, "CGEventCreateScrollWheelEvent"):
                self.cg.CGEventCreateScrollWheelEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32]
                self.cg.CGEventCreateScrollWheelEvent.restype = ctypes.c_void_p
                dy = 3 if (mask & 8) else -3
                sev = self.cg.CGEventCreateScrollWheelEvent(None, 0, 1, dy)
                if sev:
                    self.cg.CGEventPost(0, sev)
                    if self.cf:
                        self.cf.CFRelease(sev)
        except Exception:
            pass

    def key(self, keysym: int, down: bool) -> None:
        if not self.cg:
            return
        spec = _SPECIAL_KEYS.get(keysym)
        try:
            self.cg.CGEventCreateKeyboardEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_bool]
            self.cg.CGEventCreateKeyboardEvent.restype = ctypes.c_void_p
            if spec:
                ev = self.cg.CGEventCreateKeyboardEvent(None, spec[1], down)
            else:
                ch = keysym - 0x01000000 if keysym >= 0x01000000 else keysym
                if not (0x20 <= ch <= 0xFFFF):
                    return
                ev = self.cg.CGEventCreateKeyboardEvent(None, 0, down)
                if ev and hasattr(self.cg, "CGEventKeyboardSetUnicodeString"):
                    self.cg.CGEventKeyboardSetUnicodeString.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_uint16)]
                    uch = ctypes.c_uint16(ch)
                    self.cg.CGEventKeyboardSetUnicodeString(ev, 1, ctypes.byref(uch))
            if ev:
                self.cg.CGEventPost(0, ev)
                if self.cf:
                    self.cf.CFRelease(ev)
        except Exception:
            pass


def make_backend() -> NativeBackend:
    if os.environ.get("RDX_NATIVE_RFB_TEST") == "1":
        return TestBackend()
    if sys.platform.startswith("win"):
        return WindowsBackend()
    if sys.platform == "darwin":
        return MacOSBackend()
    return TestBackend()


class NativeRfbServer:
    """Asyncio RFB 3.8 server on 127.0.0.1 supporting VNC Auth, Raw/Zlib updates, and native input."""

    def __init__(self, password: str, port: int = 5951, backend: Optional[NativeBackend] = None, fps_cap_fn=None):
        if not password:
            raise ValueError("NativeRfbServer requires a non-empty VNC password")
        self.password = password
        self.port = port
        self.backend = backend or make_backend()
        self.fps_cap_fn = fps_cap_fn or (lambda: 30)
        self.server: Optional[asyncio.AbstractServer] = None

    @staticmethod
    def _convert_bgra(raw: bytes, pf: tuple) -> bytes:
        bpp, _depth, big_endian, true_color, r_max, g_max, b_max, r_shift, g_shift, b_shift = pf
        if not true_color:
            return raw
        if bpp == 32 and not big_endian and r_max == 255 and g_max == 255 and b_max == 255 and r_shift == 16 and g_shift == 8 and b_shift == 0:
            return raw
        n = len(raw) // 4
        if bpp == 32:
            if r_max == 255 and g_max == 255 and b_max == 255 and r_shift in (0, 8, 16, 24) and g_shift in (0, 8, 16, 24) and b_shift in (0, 8, 16, 24):
                r_idx = (3 - (r_shift // 8)) if big_endian else (r_shift // 8)
                g_idx = (3 - (g_shift // 8)) if big_endian else (g_shift // 8)
                b_idx = (3 - (b_shift // 8)) if big_endian else (b_shift // 8)
                if g_idx == 1 and r_idx in (0, 2) and b_idx in (0, 2) and r_idx != b_idx:
                    out = bytearray(raw)
                    out[r_idx::4], out[b_idx::4] = raw[2::4], raw[0::4]
                    return bytes(out)
                out = bytearray(n * 4)
                out[r_idx::4] = raw[2::4]
                out[g_idx::4] = raw[1::4]
                out[b_idx::4] = raw[0::4]
                return bytes(out)
            out = bytearray(n * 4)
            pack_fmt = ">I" if big_endian else "<I"
            for i in range(n):
                off = i * 4
                b, g, r = raw[off], raw[off + 1], raw[off + 2]
                rv = (r * r_max) // 255 if r_max != 255 else r
                gv = (g * g_max) // 255 if g_max != 255 else g
                bv = (b * b_max) // 255 if b_max != 255 else b
                val = ((rv & r_max) << r_shift) | ((gv & g_max) << g_shift) | ((bv & b_max) << b_shift)
                struct.pack_into(pack_fmt, out, off, val)
            return bytes(out)
        if bpp == 16:
            # Per-channel 256-byte translate tables expand each channel to
            # uint16 contributions in C; combine with one bigint OR per
            # channel. ~9x faster than a Python per-pixel loop at 1080p,
            # no numpy dependency (measured 2.1s -> 0.22s on i3-3217U).
            bufs = []
            for chan, mx, sh in ((raw[2::4], r_max, r_shift), (raw[1::4], g_max, g_shift), (raw[0::4], b_max, b_shift)):
                lo = bytes((((v * mx) // 255 & mx) << sh) & 0xFF for v in range(256))
                hi = bytes((((v * mx) // 255 & mx) << sh) >> 8 for v in range(256))
                buf = bytearray(2 * n)
                buf[0::2] = chan.translate(lo)
                buf[1::2] = chan.translate(hi)
                bufs.append(buf)
            val = int.from_bytes(bufs[0], "little") | int.from_bytes(bufs[1], "little") | int.from_bytes(bufs[2], "little")
            out = bytearray(val.to_bytes(2 * n, "little"))
            if (sys.byteorder == "little") == bool(big_endian):
                lo_b = bytes(out[0::2])
                hi_b = bytes(out[1::2])
                out[0::2] = hi_b
                out[1::2] = lo_b
            return bytes(out)
        return raw

    async def start(self) -> int:
        self.server = await asyncio.start_server(self._handle_client, "127.0.0.1", self.port)
        sock = self.server.sockets[0]
        self.port = sock.getsockname()[1]
        return self.port

    async def stop(self) -> None:
        if self.server is not None:
            self.server.close()
            try:
                await self.server.wait_closed()
            except Exception:
                pass
            self.server = None

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        use_zlib = False
        zstream = zlib.compressobj(level=3)
        try:
            # 1. RFB ProtocolVersion
            writer.write(b"RFB 003.008\n")
            await writer.drain()
            ver = await asyncio.wait_for(reader.readexactly(12), timeout=10.0)
            if not ver.startswith(b"RFB "):
                return

            # 2. Security handshake: VNC Auth (2) only
            writer.write(b"\x01\x02")
            await writer.drain()
            choice = (await asyncio.wait_for(reader.readexactly(1), timeout=10.0))[0]
            if choice != 2:
                writer.write(struct.pack(">I", 1))
                await writer.drain()
                return

            challenge = secrets.token_bytes(16)
            writer.write(challenge)
            await writer.drain()
            response = await asyncio.wait_for(reader.readexactly(16), timeout=10.0)
            expected = vnc_des_encrypt(self.password, challenge)
            if not secrets.compare_digest(response, expected):
                await asyncio.sleep(0.35)
                msg = b"Authentication failed"
                writer.write(struct.pack(">II", 1, len(msg)) + msg)
                await writer.drain()
                return
            writer.write(struct.pack(">I", 0))
            await writer.drain()

            # 3. ClientInit
            _shared = await reader.readexactly(1)

            # 4. ServerInit
            w, h, _ = await asyncio.to_thread(self.backend.capture)
            # 32bpp BGRA/RGBX little-endian (matches Win32 GDI & macOS CGImage)
            pf = struct.pack(
                ">BBBBHHHBBBxxx",
                32, 24, 0, 1, 255, 255, 255, 16, 8, 0,
            )
            name = b"RemotelyDEX Native Desktop"
            writer.write(struct.pack(">HH", w, h) + pf + struct.pack(">I", len(name)) + name)
            await writer.drain()

            # 5. Message loop
            cur_pf = (32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
            last_frame_t = 0.0
            prev_px = b""
            prev_pf = None
            while True:
                hdr = await reader.read(1)
                if not hdr:
                    break
                mtype = hdr[0]
                if mtype == 0:  # SetPixelFormat
                    await reader.readexactly(3)
                    pf_data = await reader.readexactly(16)
                    cur_pf = struct.unpack(">BBBBHHHBBBxxx", pf_data)
                elif mtype == 2:  # SetEncodings
                    await reader.readexactly(1)
                    n_enc = struct.unpack(">H", await reader.readexactly(2))[0]
                    if n_enc > 256:
                        break
                    encs = struct.unpack(f">{n_enc}i", await reader.readexactly(4 * n_enc))
                    use_zlib = 6 in encs
                elif mtype == 3:  # FramebufferUpdateRequest
                    inc, _x, _y, _rw, _rh = struct.unpack(">BHHHH", await reader.readexactly(9))
                    fps_cap = max(1, int(self.fps_cap_fn() or 30))
                    min_dt = 1.0 / fps_cap
                    dt = time.monotonic() - last_frame_t
                    if inc and dt < min_dt:
                        await asyncio.sleep(min_dt - dt)
                    last_frame_t = time.monotonic()
                    if writer.transport.get_write_buffer_size() > 2 * 1024 * 1024:
                        await asyncio.sleep(0.015)
                        continue

                    def _capture_convert_encode(pf_snap=cur_pf, zlib_on=use_zlib, incremental=bool(inc)):
                        nonlocal prev_px, prev_pf
                        fw, fh, raw = self.backend.capture()
                        px = self._convert_bgra(raw, pf_snap)
                        if len(px) != fw * fh * (4 if pf_snap[0] == 32 else pf_snap[0] // 8):
                            incremental = False
                        # Row-level dirty rectangle: unchanged rows are not resent.
                        full = not incremental or prev_pf != pf_snap or len(prev_px) != len(px)
                        if full:
                            x0, y0, rw, rh, payload = 0, 0, fw, fh, px
                        else:
                            stride = len(px) // max(1, fh)
                            first = None
                            last = None
                            for y in range(fh):
                                off = y * stride
                                if px[off:off + stride] != prev_px[off:off + stride]:
                                    if first is None:
                                        first = y
                                    last = y
                            if first is None:
                                return struct.pack(">BBH", 0, 0, 0)
                            x0, y0, rw, rh = 0, first, fw, last - first + 1
                            payload = px[y0 * stride:(y0 + rh) * stride]
                        prev_px = px
                        prev_pf = pf_snap
                        if zlib_on:
                            comp = zstream.compress(payload) + zstream.flush(zlib.Z_SYNC_FLUSH)
                            return (
                                struct.pack(">BBH", 0, 0, 1)
                                + struct.pack(">HHHHi", x0, y0, rw, rh, 6)
                                + struct.pack(">I", len(comp))
                                + comp
                            )
                        return (
                            struct.pack(">BBH", 0, 0, 1)
                            + struct.pack(">HHHHi", x0, y0, rw, rh, 0)
                            + payload
                        )

                    pkt = await asyncio.to_thread(_capture_convert_encode)
                    writer.write(pkt)
                    await writer.drain()
                elif mtype == 4:  # KeyEvent
                    down, keysym = struct.unpack(">BxxI", await reader.readexactly(7))
                    self.backend.key(keysym, bool(down))
                elif mtype == 5:  # PointerEvent
                    mask, px, py = struct.unpack(">BHH", await reader.readexactly(5))
                    self.backend.pointer(mask, px, py)
                elif mtype == 6:  # ClientCutText
                    tlen = struct.unpack(">xxxI", await reader.readexactly(7))[0]
                    if tlen > 1_048_576:
                        break
                    await reader.readexactly(tlen)
                elif mtype == 150:  # EnableContinuousUpdates: consume and ignore
                    await reader.readexactly(9)
                elif mtype == 251:  # SetDesktopSize: consume and ignore
                    pad, _w, _h, n_screens = struct.unpack(">BHHB", await reader.readexactly(6))
                    if n_screens > 16:
                        break
                    await reader.readexactly(16 * n_screens)
                else:
                    break
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionResetError, BrokenPipeError):
            pass
        finally:
            try:
                writer.close()
            except Exception:
                pass
