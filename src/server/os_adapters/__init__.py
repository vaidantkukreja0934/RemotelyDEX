"""Cross-platform OS adapter registry for RemotelyDEX."""
import os
import sys

from .base import PlatformAdapter


def _detect_platform() -> str:
    override = os.environ.get("RDX_PLATFORM", "").strip().lower()
    if override in ("linux", "windows", "macos"):
        return override
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


PLATFORM_NAME = _detect_platform()
IS_LINUX = PLATFORM_NAME == "linux"
IS_WINDOWS = PLATFORM_NAME == "windows"
IS_MACOS = PLATFORM_NAME == "macos"


def create_adapter(name: str = PLATFORM_NAME) -> PlatformAdapter:
    if name == "windows":
        from .windows import WindowsAdapter
        return WindowsAdapter()
    if name == "macos":
        from .macos import MacOSAdapter
        return MacOSAdapter()
    from .linux import LinuxAdapter
    return LinuxAdapter()


ADAPTER: PlatformAdapter = create_adapter(PLATFORM_NAME)


def get_adapter() -> PlatformAdapter:
    return ADAPTER
