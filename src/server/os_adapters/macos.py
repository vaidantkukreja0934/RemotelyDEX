"""macOS native OS adapter using Darwin/Cocoa/CoreGraphics/launchctl/osascript."""
import asyncio
import ctypes
import ctypes.util
import json
import os
import platform as py_platform
import re
import shutil
import subprocess
import sys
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


class MacOSAdapter(PlatformAdapter):
    name = "macos"

    def data_dir(self) -> Path:
        override = os.environ.get("RDX_DATA", "").strip()
        if override:
            return Path(override)
        return Path.home() / "Library" / "Application Support" / "RemotelyDEX" / "data"

    def uptime(self) -> float:
        if sys.platform != "darwin":
            return 0.0
        try:
            out = subprocess.check_output(["sysctl", "-n", "kern.boottime"], text=True, timeout=2)
            m = re.search(r"sec\s*=\s*(\d+)", out)
            if m:
                return max(0.0, time.time() - int(m.group(1)))
        except Exception:
            pass
        return 0.0

    def os_release(self) -> Dict[str, str]:
        if sys.platform == "darwin":
            try:
                ver = subprocess.check_output(["sw_vers", "-productVersion"], text=True, timeout=2).strip()
                return {"PRETTY_NAME": f"macOS {ver}"}
            except Exception:
                pass
        return {"PRETTY_NAME": f"macOS {py_platform.mac_ver()[0]}".strip()}

    def cpu_model(self) -> str:
        if sys.platform == "darwin":
            try:
                out = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=2).strip()
                if out:
                    return out
            except Exception:
                pass
        return py_platform.machine() or "Apple Silicon"

    def meminfo(self) -> dict:
        if sys.platform != "darwin":
            return super().meminfo()
        try:
            total = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=2).strip())
            vm = subprocess.check_output(["vm_stat"], text=True, timeout=2)
            ps_m = re.search(r"page size of (\d+) bytes", vm)
            page = int(ps_m.group(1)) if ps_m else 16384
            vals = {}
            for ln in vm.splitlines():
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    v_num = v.strip().rstrip(".")
                    if v_num.isdigit():
                        vals[k.strip()] = int(v_num) * page
            free = vals.get("Pages free", 0) + vals.get("Pages speculative", 0)
            inactive = vals.get("Pages inactive", 0)
            wired = vals.get("Pages wired down", 0)
            active = vals.get("Pages active", 0)
            comp = vals.get("Pages occupied by compressor", 0)
            used = wired + active + comp
            return {
                "total": total,
                "used": min(total, used),
                "cached": inactive,
                "free": free,
                "swap_total": 0,
                "swap_used": 0,
            }
        except Exception:
            return super().meminfo()

    def cpu_stat(self) -> dict:
        if sys.platform != "darwin":
            return {}
        try:
            out = subprocess.check_output(["top", "-l", "1", "-n", "0"], text=True, errors="ignore", timeout=3)
            m = re.search(r"CPU usage:\s*([\d.]+)%\s*user,\s*([\d.]+)%\s*sys,\s*([\d.]+)%\s*idle", out)
            if m:
                u, sy, idl = float(m.group(1)), float(m.group(2)), float(m.group(3))
                # Store synthetic cumulative counters scaled by 1000 for Sampler delta compat
                return {"_pct": round(u + sy, 1), "_idle": idl}
        except Exception:
            pass
        return {}

    def net_bytes(self) -> Tuple[int, int]:
        if sys.platform != "darwin":
            return 0, 0
        rx = tx = 0
        try:
            out = subprocess.check_output(["netstat", "-ibn"], text=True, errors="ignore", timeout=3)
            seen = set()
            for ln in out.splitlines()[1:]:
                parts = ln.split()
                if len(parts) < 10:
                    continue
                iface = parts[0].rstrip("*")
                if iface.startswith("lo") or iface in seen:
                    continue
                if parts[6].isdigit() and parts[9].isdigit():
                    seen.add(iface)
                    rx += int(parts[6])
                    tx += int(parts[9])
        except Exception:
            pass
        return rx, tx

    def processes(self, prev_procs: dict, prev_ts: float):
        if sys.platform != "darwin":
            return [], prev_procs, prev_ts
        rows = []
        try:
            out = subprocess.check_output(["ps", "-axo", "pid,pcpu,rss,comm"], text=True, errors="ignore", timeout=3)
            for ln in out.splitlines()[1:]:
                parts = ln.strip().split(None, 3)
                if len(parts) < 4:
                    continue
                pid = int(parts[0])
                cpu = float(parts[1])
                rss = int(parts[2]) * 1024
                name = os.path.basename(parts[3])
                rows.append((cpu, name, rss, pid))
            rows.sort(reverse=True)
        except Exception:
            pass
        return [dict(name=n, cpu=round(c, 1), mem=m, pid=p) for c, n, m, p in rows[:12]], prev_procs, time.time()

    def disks(self) -> list:
        out = []
        if sys.platform != "darwin":
            return out
        try:
            for mp in ["/", "/System/Volumes/Data"]:
                if os.path.exists(mp):
                    u = shutil.disk_usage(mp)
                    out.append({"mount": mp, "fs": "apfs", "total": u.total, "used": u.used})
        except Exception:
            pass
        return out[:6]

    def vpn_status(self) -> dict:
        ifaces = []
        if sys.platform == "darwin":
            try:
                out = subprocess.check_output(["ifconfig", "-l"], text=True, timeout=2)
                for n in out.split():
                    if n.startswith(("utun", "wg", "tailscale")):
                        ifaces.append(n)
            except Exception:
                pass
        ts_app = Path("/Applications/Tailscale.app").exists() or bool(shutil.which("tailscale"))
        return {
            "vpn_detected": bool(ifaces) or ts_app,
            "interfaces": sorted(ifaces),
            "tailscale_installed": ts_app,
        }

    async def service_visibility(self) -> list:
        checks = [
            ("com.remotelydex.server", "user", "RemotelyDEX LaunchAgent"),
            ("com.tailscale.ipn.macsys", "system", "Tailscale private VPN"),
            ("com.apple.screensharing", "system", "macOS Screen Sharing"),
            ("com.openssh.sshd", "system", "OpenSSH server"),
        ]
        services = []
        if sys.platform != "darwin":
            return [{"name": n, "scope": sc, "state": "unknown", "description": d} for n, sc, d in checks]
        rc, out = await _run_quiet("launchctl", "list", timeout=3)
        lines = out.splitlines() if rc == 0 else []
        for name, scope, desc in checks:
            found = any(name in ln for ln in lines)
            state = "active" if (found or name == "com.remotelydex.server") else "inactive"
            services.append({"name": name, "scope": scope, "state": state, "description": desc})
        return services

    async def audio_state(self) -> dict:
        if sys.platform != "darwin" or not shutil.which("osascript"):
            return {"available": False, "muted": None}
        rc, out = await _run_quiet("osascript", "-e", "output muted of (get volume settings)", timeout=3)
        if rc == 0 and out.strip().lower() in ("true", "false"):
            return {"available": True, "muted": out.strip().lower() == "true"}
        return {"available": False, "muted": None}

    async def toggle_mute(self) -> Tuple[bool, str]:
        if sys.platform != "darwin" or not shutil.which("osascript"):
            return False, "No audio control found"
        rc, _ = await _run_quiet(
            "osascript", "-e", "set volume output muted not (output muted of (get volume settings))", timeout=3
        )
        return (True, "") if rc == 0 else (False, "Failed to toggle macOS audio mute")

    async def lock_screen(self) -> Tuple[bool, str]:
        if sys.platform != "darwin":
            return False, "Could not lock the screen"
        cgs = "/System/Library/CoreServices/Menu Extras/User.menu/Contents/Resources/CGSession"
        if Path(cgs).exists():
            rc, _ = await _run_quiet(cgs, "-suspend", timeout=4)
            if rc == 0:
                return True, ""
        rc, _ = await _run_quiet("pmset", "displaysleepnow", timeout=4)
        return (True, "") if rc == 0 else (False, "Could not lock the macOS screen")

    async def power_action(self, action: str) -> Tuple[int, str]:
        if action == "sleep":
            return await _run_quiet("pmset", "sleepnow", timeout=10)
        if action == "restart":
            return await _run_quiet("osascript", "-e", 'tell application "System Events" to restart', timeout=10)
        if action == "shutdown":
            return await _run_quiet("osascript", "-e", 'tell application "System Events" to shut down', timeout=10)
        return 1, f"Unknown power action: {action}"

    def desktop_available(self) -> bool:
        if sys.platform != "darwin":
            return False
        # Aqua GUI session check
        return os.environ.get("TERM_PROGRAM") is not None or Path("/System/Library/CoreServices/Dock.app").exists()

    def desktop_session_info(self) -> dict:
        avail = self.desktop_available()
        return {
            "type": "aqua",
            "x11_available": avail,
            "capture_supported": avail,
            "guidance": (
                "Native macOS Aqua desktop capture (CoreGraphics + CGEvent RFB) is available. "
                "Grant Screen Recording and Accessibility permissions to Terminal/Python in System Settings -> Privacy & Security."
                if avail
                else "No active macOS Aqua GUI session detected."
            ),
        }

    async def list_monitors(self) -> list:
        if sys.platform != "darwin":
            return []
        try:
            cg_path = ctypes.util.find_library("CoreGraphics")
            if cg_path:
                cg = ctypes.CDLL(cg_path)
                main_id = cg.CGMainDisplayID()
                w = cg.CGDisplayPixelsWide(main_id)
                h = cg.CGDisplayPixelsHigh(main_id)
                if w > 0 and h > 0:
                    return [{"name": "Main Display", "primary": True, "width": int(w), "height": int(h), "x": 0, "y": 0}]
        except Exception:
            pass
        return []

    def shortcut_suggestions(self) -> Dict[str, str]:
        return {
            "Finder": "Finder",
            "Terminal": "Terminal",
            "Safari": "Safari",
            "TextEdit": "TextEdit",
            "Visual Studio Code": "VS Code",
        }

    def shortcut_exists(self, cmd: str) -> bool:
        if Path(f"/Applications/{cmd}.app").exists() or Path(f"/System/Applications/{cmd}.app").exists():
            return True
        return bool(shutil.which(cmd))

    async def launch_shortcut(self, cmd: str) -> Tuple[bool, str]:
        if Path(f"/Applications/{cmd}.app").exists() or Path(f"/System/Applications/{cmd}.app").exists():
            rc, out = await _run_quiet("open", "-a", cmd, timeout=5)
            return (True, "") if rc == 0 else (False, out or f"Failed to open {cmd}")
        exe = shutil.which(cmd)
        if not exe:
            return False, f"Application '{cmd}' not found on host"
        await asyncio.create_subprocess_exec(exe, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        return True, ""

    def default_shell(self) -> str:
        return os.environ.get("SHELL") or "/bin/zsh"
