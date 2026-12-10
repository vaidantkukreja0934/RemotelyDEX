"""Base interface for RemotelyDEX native operating-system adapters."""
import os
import socket
from pathlib import Path
from typing import Dict, List, Optional, Tuple


class PlatformAdapter:
    name: str = "linux"

    def data_dir(self) -> Path:
        override = os.environ.get("RDX_DATA", "").strip()
        if override:
            return Path(override)
        return Path.home() / ".local" / "share" / "remotelydex" / "data"

    def chmod_private(self, path: Path, mode: int = 0o600) -> None:
        try:
            os.chmod(path, mode)
        except OSError:
            pass

    def uptime(self) -> float:
        return 0.0

    def os_release(self) -> Dict[str, str]:
        return {"PRETTY_NAME": self.name.capitalize()}

    def cpu_model(self) -> str:
        return "CPU"

    def load_avg(self) -> Tuple[float, float, float]:
        try:
            return os.getloadavg()
        except (OSError, AttributeError):
            return (0.0, 0.0, 0.0)

    def temp(self) -> Optional[int]:
        return None

    def meminfo(self) -> dict:
        return {"total": 0, "used": 0, "cached": 0, "free": 0, "swap_total": 0, "swap_used": 0}

    def cpu_stat(self) -> dict:
        return {}

    def net_bytes(self) -> Tuple[int, int]:
        return 0, 0

    def processes(self, prev_procs: dict, prev_ts: float) -> Tuple[list, dict, float]:
        return [], prev_procs, prev_ts

    def disks(self) -> list:
        return []

    def local_ip(self) -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return ""

    def vpn_status(self) -> dict:
        return {"vpn_detected": False, "interfaces": [], "tailscale_installed": False}

    async def service_visibility(self) -> list:
        return []

    async def audio_state(self) -> dict:
        return {"available": False, "muted": None}

    async def toggle_mute(self) -> Tuple[bool, str]:
        return False, "No audio control found"

    async def lock_screen(self) -> Tuple[bool, str]:
        return False, "Could not lock the screen"

    async def power_action(self, action: str) -> Tuple[int, str]:
        return 1, f"Unsupported power action: {action}"

    def desktop_available(self) -> bool:
        return False

    def desktop_session_info(self) -> dict:
        return {
            "type": self.name,
            "x11_available": False,
            "capture_supported": False,
            "guidance": "Desktop capture status unknown.",
        }

    async def list_monitors(self) -> list:
        return []

    def shortcut_suggestions(self) -> Dict[str, str]:
        return {}

    def shortcut_exists(self, cmd: str) -> bool:
        return False

    async def launch_shortcut(self, cmd: str) -> Tuple[bool, str]:
        return False, f"Executable '{cmd}' not found on host"

    def default_shell(self) -> str:
        return os.environ.get("SHELL") or "/bin/sh"
