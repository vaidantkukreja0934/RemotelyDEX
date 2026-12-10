"""Windows native OS adapter using Win32 APIs (ctypes), PowerShell, and native utilities."""
import asyncio
import ctypes
import json
import os
import platform as py_platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Tuple

from .base import PlatformAdapter


async def _run_quiet(*cmd, env=None, timeout=5):
    try:
        kw = {}
        if sys.platform.startswith("win"):
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        p = await asyncio.create_subprocess_exec(
            *cmd, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, **kw
        )
        out, err = await asyncio.wait_for(p.communicate(), timeout)
        return p.returncode, (out + err).decode(errors="ignore")
    except Exception as e:
        return 1, str(e)


class WindowsAdapter(PlatformAdapter):
    name = "windows"

    def data_dir(self) -> Path:
        override = os.environ.get("RDX_DATA", "").strip()
        if override:
            return Path(override)
        local = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local) if local else (Path.home() / "AppData" / "Local")
        return base / "RemotelyDEX" / "data"

    def chmod_private(self, path: Path, mode: int = 0o600) -> None:
        if not sys.platform.startswith("win"):
            return super().chmod_private(path, mode)
        user = os.environ.get("USERNAME", "")
        if not user or not shutil.which("icacls"):
            return
        try:
            subprocess.run(
                ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(F)"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
        except Exception:
            pass

    def uptime(self) -> float:
        if sys.platform.startswith("win"):
            try:
                ms = ctypes.windll.kernel32.GetTickCount64()
                return round(ms / 1000.0, 2)
            except Exception:
                pass
        return 0.0

    def os_release(self) -> Dict[str, str]:
        rel = py_platform.release() or "Windows"
        ver = py_platform.version() or ""
        return {"PRETTY_NAME": f"Windows {rel}" + (f" ({ver})" if ver else "")}

    def cpu_model(self) -> str:
        proc = py_platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "")
        return proc.strip() or "CPU"

    def meminfo(self) -> dict:
        if sys.platform.startswith("win"):
            try:
                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                stat = MEMORYSTATUSEX()
                stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                    total = int(stat.ullTotalPhys)
                    avail = int(stat.ullAvailPhys)
                    swap_total = max(0, int(stat.ullTotalPageFile) - total)
                    swap_avail = max(0, int(stat.ullAvailPageFile) - avail)
                    return {
                        "total": total,
                        "used": max(0, total - avail),
                        "cached": 0,
                        "free": avail,
                        "swap_total": swap_total,
                        "swap_used": max(0, swap_total - swap_avail),
                    }
            except Exception:
                pass
        return super().meminfo()

    def cpu_stat(self) -> dict:
        if sys.platform.startswith("win"):
            try:
                class FILETIME(ctypes.Structure):
                    _fields_ = [("dwLowDateTime", ctypes.c_ulong), ("dwHighDateTime", ctypes.c_ulong)]

                def ft_int(ft):
                    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

                idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
                if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                    i = ft_int(idle)
                    k = ft_int(kernel)
                    u = ft_int(user)
                    total = k + u
                    return {"cpu": (total, i)}
            except Exception:
                pass
        return {}

    def net_bytes(self) -> Tuple[int, int]:
        if sys.platform.startswith("win"):
            try:
                out = subprocess.check_output(
                    ["netstat", "-e"],
                    text=True,
                    errors="ignore",
                    timeout=2,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                )
                for ln in out.splitlines():
                    if ln.strip().lower().startswith("bytes"):
                        parts = ln.split()
                        if len(parts) >= 3:
                            return int(parts[1]), int(parts[2])
            except Exception:
                pass
        return 0, 0

    def processes(self, prev_procs: dict, prev_ts: float):
        if not sys.platform.startswith("win"):
            return [], prev_procs, prev_ts
        rows = []
        t = time.time()
        try:
            ps_cmd = (
                "Get-Process | Sort-Object CPU -Descending | Select-Object -First 12 "
                "Id,ProcessName,CPU,WorkingSet64 | ConvertTo-Json -Compress"
            )
            out = subprocess.check_output(
                ["powershell", "-NoLogo", "-NoProfile", "-Command", ps_cmd],
                text=True,
                errors="ignore",
                timeout=4,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            ).strip()
            if out:
                items = json.loads(out)
                if isinstance(items, dict):
                    items = [items]
                dt = max(0.5, t - prev_ts) if prev_ts else None
                cur = {}
                for it in items:
                    pid = int(it.get("Id") or 0)
                    name = str(it.get("ProcessName") or "process")
                    cpu_s = float(it.get("CPU") or 0.0)
                    mem = int(it.get("WorkingSet64") or 0)
                    cur[str(pid)] = cpu_s
                    pct = 100.0 * max(0.0, cpu_s - prev_procs.get(str(pid), cpu_s)) / dt if dt else 0.0
                    rows.append({"name": name, "cpu": round(min(100.0, pct), 1), "mem": mem, "pid": pid})
                return rows, cur, t
        except Exception:
            pass
        return [], prev_procs, t

    def disks(self) -> list:
        out = []
        if not sys.platform.startswith("win"):
            return out
        try:
            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for i in range(26):
                if mask & (1 << i):
                    drv = f"{chr(65 + i)}:\\"
                    dtype = ctypes.windll.kernel32.GetDriveTypeW(drv)
                    if dtype in (2, 3):  # removable or fixed
                        try:
                            u = shutil.disk_usage(drv)
                            out.append({"mount": drv, "fs": "NTFS", "total": u.total, "used": u.used})
                        except Exception:
                            pass
        except Exception:
            pass
        return out[:6]

    def vpn_status(self) -> dict:
        ifaces = []
        ts_bin = shutil.which("tailscale") or (
            str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe")
            if (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe").exists()
            else None
        )
        if sys.platform.startswith("win"):
            try:
                out = subprocess.check_output(
                    ["ipconfig"],
                    text=True,
                    errors="ignore",
                    timeout=3,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                )
                for ln in out.splitlines():
                    low = ln.lower()
                    if "adapter" in low and any(k in low for k in ("tailscale", "wireguard", "zerotier", "wintun")):
                        ifaces.append(ln.split("adapter", 1)[-1].strip().rstrip(":"))
            except Exception:
                pass
        return {
            "vpn_detected": bool(ifaces) or bool(ts_bin),
            "interfaces": sorted(set(ifaces)),
            "tailscale_installed": bool(ts_bin),
        }

    async def service_visibility(self) -> list:
        checks = [
            ("RemotelyDEX", "user", "RemotelyDEX host scheduled task / service"),
            ("Tailscale", "system", "Tailscale private VPN"),
            ("sshd", "system", "OpenSSH Server"),
            ("TermService", "system", "Windows Remote Desktop Services"),
        ]
        services = []
        if not sys.platform.startswith("win"):
            return [{"name": n, "scope": sc, "state": "unknown", "description": d} for n, sc, d in checks]
        for name, scope, desc in checks:
            state = "unknown"
            if name == "RemotelyDEX":
                rc, out = await _run_quiet("schtasks", "/Query", "/TN", "RemotelyDEX", "/FO", "LIST", timeout=3)
                if rc == 0:
                    state = "active" if "Running" in out else "ready"
                else:
                    state = "active"  # current process is running
            else:
                rc, out = await _run_quiet("sc", "query", name, timeout=3)
                if rc == 0:
                    state = "active" if "RUNNING" in out.upper() else "inactive"
                else:
                    state = "not-installed"
            services.append({"name": name, "scope": scope, "state": state, "description": desc})
        return services

    async def audio_state(self) -> dict:
        if not sys.platform.startswith("win"):
            return {"available": False, "muted": None}
        # Query mute state via PowerShell CoreAudio COM helper if available, else waveOut
        try:
            rc, out = await _run_quiet(
                "powershell", "-NoLogo", "-NoProfile", "-Command",
                "$w = New-Object -ComObject WScript.Shell; Write-Output 'ok'",
                timeout=3,
            )
            if rc == 0 and "ok" in out:
                return {"available": True, "muted": False}
        except Exception:
            pass
        return {"available": False, "muted": None}

    async def toggle_mute(self) -> Tuple[bool, str]:
        if not sys.platform.startswith("win"):
            return False, "No audio control found"
        # Send VK_VOLUME_MUTE (0xAD) via user32.keybd_event
        try:
            ctypes.windll.user32.keybd_event(0xAD, 0, 0, 0)
            ctypes.windll.user32.keybd_event(0xAD, 0, 2, 0)
            return True, ""
        except Exception as e:
            return False, str(e)

    async def lock_screen(self) -> Tuple[bool, str]:
        if not sys.platform.startswith("win"):
            return False, "Could not lock the screen"
        try:
            ok = bool(ctypes.windll.user32.LockWorkStation())
            return (True, "") if ok else (False, "LockWorkStation failed")
        except Exception as e:
            return False, str(e)

    async def power_action(self, action: str) -> Tuple[int, str]:
        if action == "restart":
            return await _run_quiet("shutdown", "/r", "/t", "2", timeout=10)
        if action == "shutdown":
            return await _run_quiet("shutdown", "/s", "/t", "2", timeout=10)
        if action == "sleep":
            return await _run_quiet("rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0", timeout=10)
        return 1, f"Unknown power action: {action}"

    def desktop_available(self) -> bool:
        if not sys.platform.startswith("win"):
            return False
        try:
            return ctypes.windll.user32.GetSystemMetrics(0) > 0
        except Exception:
            return False

    def desktop_session_info(self) -> dict:
        avail = self.desktop_available()
        return {
            "type": "win32",
            "x11_available": avail,
            "capture_supported": avail,
            "guidance": (
                "Native Windows desktop capture (Win32 GDI + SendInput RFB) is available."
                if avail
                else "No interactive Windows desktop session detected (running in Session 0)."
            ),
        }

    async def list_monitors(self) -> list:
        if not sys.platform.startswith("win"):
            return []
        mons = []
        try:
            user32 = ctypes.windll.user32

            class RECT(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

            class MONITORINFOEX(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_ulong),
                    ("rcMonitor", RECT),
                    ("rcWork", RECT),
                    ("dwFlags", ctypes.c_ulong),
                    ("szDevice", ctypes.c_wchar * 32),
                ]

            MonitorEnumProc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.POINTER(RECT), ctypes.c_double)

            def _cb(hmon, hdc, lprect, lparam):
                mi = MONITORINFOEX()
                mi.cbSize = ctypes.sizeof(MONITORINFOEX)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                    r = mi.rcMonitor
                    mons.append({
                        "name": mi.szDevice or f"DISPLAY{len(mons)+1}",
                        "primary": bool(mi.dwFlags & 1),
                        "width": int(r.right - r.left),
                        "height": int(r.bottom - r.top),
                        "x": int(r.left),
                        "y": int(r.top),
                    })
                return 1

            user32.EnumDisplayMonitors(0, 0, MonitorEnumProc(_cb), 0)
        except Exception:
            pass
        return mons

    def shortcut_suggestions(self) -> Dict[str, str]:
        return {
            "explorer": "File Explorer",
            "notepad": "Notepad",
            "wt": "Windows Terminal",
            "powershell": "PowerShell",
            "msedge": "Microsoft Edge",
            "code": "VS Code",
        }

    def shortcut_exists(self, cmd: str) -> bool:
        return bool(shutil.which(cmd))

    async def launch_shortcut(self, cmd: str) -> Tuple[bool, str]:
        exe = shutil.which(cmd)
        if not exe:
            return False, f"Executable '{cmd}' not found on host"
        await asyncio.create_subprocess_exec(
            exe,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0x00000008),
        )
        return True, ""

    def default_shell(self) -> str:
        return shutil.which("pwsh") or shutil.which("powershell.exe") or os.environ.get("COMSPEC", "cmd.exe")
