"""Linux native OS adapter (preserves existing v1.0.1 Linux implementation)."""
import asyncio
import os
import re
import shutil
import time
from pathlib import Path
from typing import Dict, Tuple

from .base import PlatformAdapter


async def _run_quiet(*cmd, env=None, timeout=5):
    try:
        p = await asyncio.create_subprocess_exec(
            *cmd, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        out, err = await asyncio.wait_for(p.communicate(), timeout)
        return p.returncode, (out + err).decode(errors="ignore")
    except Exception as e:
        return 1, str(e)


class LinuxAdapter(PlatformAdapter):
    name = "linux"

    def _display(self) -> str:
        return os.environ.get("RDX_DISPLAY", os.environ.get("DISPLAY", ":0"))

    def _xauth(self) -> str:
        return os.environ.get("RDX_XAUTHORITY", os.environ.get("XAUTHORITY", str(Path.home() / ".Xauthority")))

    def _x_env(self) -> dict:
        return dict(os.environ, DISPLAY=self._display(), XAUTHORITY=self._xauth())

    def uptime(self) -> float:
        try:
            with open("/proc/uptime") as f:
                return float(f.read().split()[0])
        except Exception:
            return 0.0

    def os_release(self) -> Dict[str, str]:
        try:
            with open("/etc/os-release") as f:
                return dict(l.strip().split("=", 1) for l in f if "=" in l)
        except Exception:
            return {"PRETTY_NAME": "Linux"}

    def cpu_model(self) -> str:
        try:
            with open("/proc/cpuinfo") as f:
                for ln in f:
                    if ln.startswith("model name"):
                        return re.sub(
                            r"\s+", " ", ln.split(":", 1)[1].replace("(R)", "").replace("(TM)", "").strip()
                        )
        except Exception:
            pass
        return "CPU"

    def temp(self):
        cpu_best = None
        any_best = None
        cpu_names = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "x86_pkg_temp", "acpitz")
        for f in Path("/sys/class/hwmon").glob("hwmon*/temp*_input"):
            try:
                v = int(f.read_text()) / 1000
                if not (5 < v < 120):
                    continue
                name_p = f.parent / "name"
                sname = name_p.read_text().strip().lower() if name_p.exists() else ""
                if any(c in sname for c in cpu_names):
                    cpu_best = max(cpu_best or 0, v)
                else:
                    any_best = max(any_best or 0, v)
            except Exception:
                pass
        for f in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
            try:
                v = int(f.read_text()) / 1000
                if not (5 < v < 120):
                    continue
                type_p = f.parent / "type"
                tname = type_p.read_text().strip().lower() if type_p.exists() else ""
                if any(c in tname for c in cpu_names):
                    cpu_best = max(cpu_best or 0, v)
                else:
                    any_best = max(any_best or 0, v)
            except Exception:
                pass
        best = cpu_best if cpu_best is not None else any_best
        return round(best) if best else None

    def meminfo(self) -> dict:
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

    def cpu_stat(self) -> dict:
        out = {}
        with open("/proc/stat") as f:
            for ln in f:
                if ln.startswith("cpu"):
                    p = ln.split()
                    v = list(map(int, p[1:9]))
                    out[p[0]] = (sum(v), v[3] + v[4])
        return out

    def net_bytes(self) -> Tuple[int, int]:
        rx = tx = 0
        with open("/proc/net/dev") as f:
            for ln in f.readlines()[2:]:
                n, d = ln.split(":")
                n = n.strip()
                fd = d.split()
                if n == "lo" or n.startswith(("docker", "br-", "veth", "virbr", "tailscale", "wg", "tun", "zt")):
                    continue
                sysdir = f"/sys/class/net/{n}"
                # Count bond masters once (skip slaves); skip bridge masters because
                # their physical ports are already counted.
                if os.path.exists(f"{sysdir}/bonding_slave") or os.path.exists(f"{sysdir}/bridge"):
                    continue
                rx += int(fd[0])
                tx += int(fd[8])
        return rx, tx

    def processes(self, prev_procs: dict, prev_ts: float):
        clk = os.sysconf("SC_CLK_TCK")
        t = time.time()
        dt = max(0.5, t - prev_ts) if prev_ts else None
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
                pc = 100.0 * (tt - prev_procs.get(pid, tt)) / clk / dt if dt else 0.0
                rows.append((pc, name, rss, int(pid)))
            except Exception:
                continue
        rows.sort(reverse=True)
        return [dict(name=n, cpu=round(c, 1), mem=m, pid=p) for c, n, m, p in rows[:12]], cur, t

    def disks(self) -> list:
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

    def vpn_status(self) -> dict:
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

    async def service_visibility(self) -> list:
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
                rc, out = await _run_quiet(*cmd, timeout=2)
                state = out.strip() or ("active" if rc == 0 else "inactive")
            services.append({"name": name, "scope": "user" if is_user else "system", "state": state, "description": desc})
        return services

    async def audio_state(self) -> dict:
        env = self._x_env()
        try:
            if shutil.which("pactl"):
                rc, out = await _run_quiet("pactl", "get-sink-mute", "@DEFAULT_SINK@", env=env, timeout=3)
                t = out.lower()
                if rc == 0 and "mute:" in t:
                    return dict(available=True, muted="yes" in t.split("mute:")[-1].split()[0])
            if shutil.which("amixer"):
                rc, out = await _run_quiet("amixer", "-q", "sget", "Master", env=env, timeout=3)
                t = out.lower()
                if rc == 0 and ("[on]" in t or "[off]" in t):
                    return dict(available=True, muted="[off]" in t)
        except Exception:
            pass
        return dict(available=False, muted=None)

    async def toggle_mute(self) -> Tuple[bool, str]:
        env = self._x_env()
        for c in (["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"], ["amixer", "-q", "set", "Master", "toggle"]):
            if shutil.which(c[0]) and (await _run_quiet(*c, env=env))[0] == 0:
                return True, ""
        return False, "No audio control found"

    async def lock_screen(self) -> Tuple[bool, str]:
        env = self._x_env()
        for c in (["cinnamon-screensaver-command", "--lock"], ["loginctl", "lock-session"], ["xdg-screensaver", "lock"]):
            if shutil.which(c[0]) and (await _run_quiet(*c, env=env))[0] == 0:
                return True, ""
        return False, "Could not lock the screen"

    async def power_action(self, action: str) -> Tuple[int, str]:
        cmd = {"restart": "reboot", "shutdown": "poweroff", "sleep": "suspend"}[action]
        return await _run_quiet("sudo", "-n", "/usr/bin/systemctl", cmd, timeout=15)

    def desktop_available(self) -> bool:
        n = self._display().lstrip(":").split(".")[0]
        return Path(f"/tmp/.X11-unix/X{n}").exists() if n.isdigit() else True

    def desktop_session_info(self) -> dict:
        x11 = self.desktop_available()
        stype = os.environ.get("XDG_SESSION_TYPE", "").strip().lower()
        if not stype:
            stype = "wayland" if os.environ.get("WAYLAND_DISPLAY") else ("x11" if x11 else "unknown")
        capture = bool(x11 and shutil.which("x11vnc"))
        if stype == "wayland" and not x11:
            guidance = (
                "Wayland session without an X11 bridge: remote desktop capture needs an X11 "
                "session - log out and choose the X11 session at login. Terminal, monitoring "
                "and power controls still work over Wayland."
            )
        elif capture:
            guidance = "X11 remote desktop capture is available."
        elif not shutil.which("x11vnc"):
            guidance = "x11vnc is not installed (sudo apt install x11vnc) - remote desktop streaming is unavailable until then."
        else:
            guidance = f"No X11 display reachable on {self._display()} - log in to the desktop first, or check RDX_DISPLAY."
        return {"type": stype, "x11_available": x11, "capture_supported": capture, "guidance": guidance}

    async def list_monitors(self) -> list:
        if not shutil.which("xrandr") or not self.desktop_available():
            return []
        rc, out = await _run_quiet("xrandr", "--query", env=self._x_env(), timeout=3)
        if rc != 0:
            return []
        mons = []
        for ln in out.splitlines():
            m = re.match(r"^(\S+)\s+connected\s+(primary\s+)?(\d+)x(\d+)\+(\d+)\+(\d+)", ln)
            if m:
                mons.append({
                    "name": m.group(1),
                    "primary": bool(m.group(2)),
                    "width": int(m.group(3)),
                    "height": int(m.group(4)),
                    "x": int(m.group(5)),
                    "y": int(m.group(6)),
                })
        return mons

    def shortcut_suggestions(self) -> Dict[str, str]:
        return {
            "nemo": "Files (Nemo)",
            "firefox": "Firefox",
            "google-chrome": "Google Chrome",
            "code": "VS Code",
            "gnome-terminal": "Terminal",
            "xed": "Text Editor",
            "gedit": "Text Editor",
        }

    def shortcut_exists(self, cmd: str) -> bool:
        return bool(shutil.which(cmd))

    async def launch_shortcut(self, cmd: str) -> Tuple[bool, str]:
        if not shutil.which(cmd):
            return False, f"Executable '{cmd}' not found on host"
        if not self.desktop_available():
            return False, "No active desktop X11 session found"
        await asyncio.create_subprocess_exec(
            cmd,
            env=self._x_env(),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
        return True, ""

    def default_shell(self) -> str:
        return os.environ.get("SHELL") or "/bin/bash"
