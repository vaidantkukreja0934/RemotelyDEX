"""System monitoring, process/service visibility, VPN detection, and diagnostics."""
import asyncio
import collections
import sys
import time

from .db import now, q
from .os_adapters import get_adapter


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
        self.last_demand_ts = 0.0
        self.last_mon_ts = 0.0

    def mark_demand(self, monitoring_view: bool = False):
        t = time.time()
        self.last_demand_ts = t
        if monitoring_view:
            self.last_mon_ts = t

    @staticmethod
    def stat():
        return get_adapter().cpu_stat()

    @staticmethod
    def netb():
        return get_adapter().net_bytes()

    def tick(self):
        s = self.stat()
        if "_pct" in s:
            self.cpu.append(float(s["_pct"]))
            self.cores = []
        elif s and self._p:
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
        rows, cur, t = get_adapter().processes(self._pp, self._pt)
        self._pp = cur
        self._pt = t
        self.procs = rows


SAMP = Sampler()

_STATIC_OSREL = None
_STATIC_CPU_MODEL = None
_TTL_CACHE = {}


def _cached(key: str, ttl: float, fn):
    t = time.time()
    hit = _TTL_CACHE.get(key)
    if hit and (t - hit[0]) < ttl:
        return hit[1]
    val = fn()
    _TTL_CACHE[key] = (t, val)
    return val


def meminfo():
    return _cached("meminfo", 2.0, lambda: get_adapter().meminfo())


def osrel():
    global _STATIC_OSREL
    if _STATIC_OSREL is None:
        _STATIC_OSREL = get_adapter().os_release()
    return _STATIC_OSREL


def cpu_model():
    global _STATIC_CPU_MODEL
    if _STATIC_CPU_MODEL is None:
        _STATIC_CPU_MODEL = get_adapter().cpu_model()
    return _STATIC_CPU_MODEL


def temp():
    return _cached("temp", 6.0, lambda: get_adapter().temp())


def disks():
    return _cached("disks", 15.0, lambda: get_adapter().disks())


def local_ip():
    return _cached("local_ip", 15.0, lambda: get_adapter().local_ip())


def vpn_status():
    """Read-only detection of Tailscale/WireGuard interfaces. Never modifies VPN config."""
    return _cached("vpn_status", 15.0, lambda: get_adapter().vpn_status())


async def service_visibility():
    """Read-only visibility into key desktop/access services."""
    return await get_adapter().service_visibility()


async def audio_state():
    t = time.time()
    hit = _TTL_CACHE.get("audio_state")
    if hit and (t - hit[0]) < 10.0:
        return hit[1]
    val = await get_adapter().audio_state()
    _TTL_CACHE["audio_state"] = (t, val)
    return val


def invalidate_audio_cache():
    _TTL_CACHE.pop("audio_state", None)


async def system_host_metrics():
    """Collect host metrics off the event loop with TTL caching so /api/system stays non-blocking."""
    def _sync_part():
        ad = get_adapter()
        return {
            "os": osrel(),
            "uptime": ad.uptime(),
            "mem": meminfo(),
            "cpu_model": cpu_model(),
            "load": ad.load_avg(),
            "temp": temp(),
            "disks": disks(),
            "ip": local_ip(),
            "vpn": vpn_status(),
            "x_ok": ad.desktop_available(),
        }
    return await asyncio.to_thread(_sync_part)


async def sampler_task():
    n = 0
    last_sess_prune = 0.0
    while True:
        t = time.time()
        mon_active = (t - SAMP.last_mon_ts) < 15.0
        any_active = (t - SAMP.last_demand_ts) < 60.0
        try:
            if mon_active:
                await asyncio.to_thread(SAMP.tick)
                if n % 3 == 0:
                    await asyncio.to_thread(SAMP.procs_tick)
            elif any_active:
                if n % 3 == 0:
                    await asyncio.to_thread(SAMP.tick)
            if (t - last_sess_prune) >= 120.0:
                last_sess_prune = t
                q("DELETE FROM sess WHERE exp<?", now())
        except Exception as e:
            print("sampler:", e, file=sys.stderr)
        n += 1
        await asyncio.sleep(1.0 if mon_active else (3.0 if any_active else 10.0))
