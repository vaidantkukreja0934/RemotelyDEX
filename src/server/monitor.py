"""System monitoring, process/service visibility, VPN detection, and diagnostics."""
import asyncio
import collections
import os
import re
import shutil
import socket
import sys
import time
from pathlib import Path

from .config import MAIN_DISPLAY, XAUTH
from .db import now, q


async def run_quiet(*cmd, env=None, timeout=5):
    try:
        p = await asyncio.create_subprocess_exec(
            *cmd, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        out, err = await asyncio.wait_for(p.communicate(), timeout)
        return p.returncode, (out + err).decode(errors="ignore")
    except Exception as e:
        return 1, str(e)


class Sampler:
    def __init__(self):
        self.cpu = collections.deque(maxlen=60)
        self.mem = collections.deque(maxlen=60)
        self.rx = collections.deque(maxlen=60)
        self.tx = collections.deque(maxlen=60)
        self.cores = []
        self.procs = []
        self._p = None
        self._n = None
        self._pp = {}
        self._pt = 0
        self.rxr = self.txr = 0.0

    @staticmethod
    def stat():
        out = {}
        with open("/proc/stat") as f:
            for ln in f:
                if ln.startswith("cpu"):
                    p = ln.split()
                    v = list(map(int, p[1:9]))
                    out[p[0]] = (sum(v), v[3] + v[4])
        return out

    @staticmethod
    def netb():
        rx = tx = 0
        with open("/proc/net/dev") as f:
            for ln in f.readlines()[2:]:
                n, d = ln.split(":")
                n = n.strip()
                fd = d.split()
                if n == "lo" or n.startswith(("docker", "br-", "veth", "virbr")):
                    continue
                rx += int(fd[0])
                tx += int(fd[8])
        return rx, tx

    def tick(self):
        s = self.stat()
        if self._p:
            self.cores = []
            for k, (t, i) in s.items():
                pt, pi = self._p.get(k, (t, i))
                dt = t - pt
                pct = 100.0 * (1 - (i - pi) / dt) if dt > 0 else 0.0
                if k == "cpu":
                    self.cpu.append(round(pct, 1))
                else:
                    self.cores.append(round(pct, 1))
        self._p = s
        m = meminfo()
        self.mem.append(round(100.0 * m["used"] / max(1, m["total"]), 1))
        rx, tx = self.netb()
        t = time.time()
        if self._n:
            dt = max(0.2, t - self._n[2])
            self.rxr = max(0, (rx - self._n[0]) / dt)
            self.txr = max(0, (tx - self._n[1]) / dt)
        self._n = (rx, tx, t)
        self.rx.append(round(self.rxr))
        self.tx.append(round(self.txr))

    def procs_tick(self):
        clk = os.sysconf("SC_CLK_TCK")
        t = time.time()
        dt = max(0.5, t - self._pt) if self._pt else None
        cur = {}
        rows = []
        page = os.sysconf("SC_PAGE_SIZE")
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open(f"/proc/{pid}/stat") as f:
                    raw = f.read()
                r = raw.rfind(")")
                name = raw[raw.find("(") + 1:r]
                fd = raw[r + 2:].split()
                tt = int(fd[11]) + int(fd[12])
                cur[pid] = tt
                rss = int(fd[21]) * page
                pc = 100.0 * (tt - self._pp.get(pid, tt)) / clk / dt if dt else 0.0
                rows.append((pc, name, rss, int(pid)))
            except Exception:
                continue
        self._pp = cur
        self._pt = t
        rows.sort(reverse=True)
        self.procs = [dict(name=n, cpu=round(c, 1), mem=m, pid=p) for c, n, m, p in rows[:12]]


SAMP = Sampler()


def meminfo():
    d = {}
    with open("/proc/meminfo") as f:
        for ln in f:
            k, v = ln.split(":")
            d[k] = int(v.split()[0]) * 1024
    total = d["MemTotal"]
    avail = d.get("MemAvailable", d["MemFree"])
    cached = d.get("Cached", 0) + d.get("Buffers", 0) + d.get("SReclaimable", 0)
    return dict(
        total=total,
        used=total - avail,
        cached=cached,
        free=d["MemFree"],
        swap_total=d.get("SwapTotal", 0),
        swap_used=d.get("SwapTotal", 0) - d.get("SwapFree", 0),
    )


def osrel():
    try:
        with open("/etc/os-release") as f:
            return dict(l.strip().split("=", 1) for l in f if "=" in l)
    except Exception:
        return {}


def cpu_model():
    try:
        with open("/proc/cpuinfo") as f:
            for ln in f:
                if ln.startswith("model name"):
                    return re.sub(r"\s+", " ", ln.split(":", 1)[1].replace("(R)", "").replace("(TM)", "").strip())
    except Exception:
        pass
    return "CPU"


def temp():
    best = None
    for f in list(Path("/sys/class/hwmon").glob("hwmon*/temp*_input")) + list(
        Path("/sys/class/thermal").glob("thermal_zone*/temp")
    ):
        try:
            v = int(f.read_text()) / 1000
            if 5 < v < 120:
                best = max(best or 0, v)
        except Exception:
            pass
    return round(best) if best else None


def disks():
    out = []
    seen = set()
    with open("/proc/mounts") as f:
        for ln in f:
            dev, mp, fs = ln.split()[:3]
            if fs not in ("ext4", "ext3", "btrfs", "xfs", "ntfs", "ntfs3", "fuseblk", "vfat", "exfat", "f2fs") or dev in seen:
                continue
            if mp.startswith(("/boot", "/snap", "/var/lib/docker")):
                continue
            try:
                u = shutil.disk_usage(mp)
            except Exception:
                continue
            seen.add(dev)
            out.append(dict(mount=mp, fs=fs, total=u.total, used=u.used))
    return out[:6]


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""


def vpn_status():
    """Read-only detection of Tailscale/WireGuard interfaces. Never modifies VPN config."""
    ifaces = []
    try:
        for name in os.listdir("/sys/class/net"):
            if name.startswith(("tailscale", "wg", "tun", "zt")):
                ifaces.append(name)
    except Exception:
        pass
    ts_present = bool(shutil.which("tailscale")) or any(i.startswith("tailscale") for i in ifaces)
    return {
        "vpn_detected": bool(ifaces) or ts_present,
        "interfaces": sorted(ifaces),
        "tailscale_installed": bool(shutil.which("tailscale")),
    }


async def service_visibility():
    """Read-only visibility into key desktop/access services."""
    services = []
    checks = [
        ("remotelydex", True, "RemotelyDEX host service"),
        ("x11vnc", False, "X11 VNC desktop bridge"),
        ("tailscaled", False, "Tailscale private VPN"),
        ("ssh", False, "OpenSSH server"),
        ("NetworkManager", False, "Network Manager"),
    ]
    has_sys = bool(shutil.which("systemctl"))
    for name, is_user, desc in checks:
        state = "unknown"
        if has_sys:
            cmd = ["systemctl", "--user", "is-active", name] if is_user else ["systemctl", "is-active", name]
            rc, out = await run_quiet(*cmd, timeout=2)
            state = out.strip() or ("active" if rc == 0 else "inactive")
        services.append({"name": name, "scope": "user" if is_user else "system", "state": state, "description": desc})
    return services


async def audio_state():
    env = dict(os.environ, DISPLAY=MAIN_DISPLAY, XAUTHORITY=XAUTH)
    try:
        if shutil.which("pactl"):
            rc, out = await run_quiet("pactl", "get-sink-mute", "@DEFAULT_SINK@", env=env, timeout=3)
            t = out.lower()
            if rc == 0 and "mute:" in t:
                return dict(available=True, muted="yes" in t.split("mute:")[-1].split()[0])
        if shutil.which("amixer"):
            rc, out = await run_quiet("amixer", "-q", "sget", "Master", env=env, timeout=3)
            t = out.lower()
            if rc == 0 and ("[on]" in t or "[off]" in t):
                return dict(available=True, muted="[off]" in t)
    except Exception:
        pass
    return dict(available=False, muted=None)


async def sampler_task():
    n = 0
    while True:
        try:
            SAMP.tick()
            if n % 3 == 0:
                SAMP.procs_tick()
            if n % 120 == 0:
                q("DELETE FROM sess WHERE exp<?", now())
        except Exception as e:
            print("sampler:", e, file=sys.stderr)
        n += 1
        await asyncio.sleep(1)
