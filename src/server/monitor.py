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


def meminfo():
    return get_adapter().meminfo()


def osrel():
    return get_adapter().os_release()


def cpu_model():
    return get_adapter().cpu_model()


def temp():
    return get_adapter().temp()


def disks():
    return get_adapter().disks()


def local_ip():
    return get_adapter().local_ip()


def vpn_status():
    """Read-only detection of Tailscale/WireGuard interfaces. Never modifies VPN config."""
    return get_adapter().vpn_status()


async def service_visibility():
    """Read-only visibility into key desktop/access services."""
    return await get_adapter().service_visibility()


async def audio_state():
    return await get_adapter().audio_state()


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
