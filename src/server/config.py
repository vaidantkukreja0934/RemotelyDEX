"""RemotelyDEX configuration and environment settings."""
import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = APP_DIR / "web"
HOME = Path.home()

DATA_DIR = Path(os.environ.get("RDX_DATA", str(HOME / ".local/share/remotelydex/data")))
HOST = os.environ.get("RDX_HOST", "127.0.0.1")
PORT = int(os.environ.get("RDX_PORT", "8770"))
BASE = os.environ.get("RDX_BASE", "").rstrip("/")
MAIN_DISPLAY = os.environ.get("RDX_DISPLAY", os.environ.get("DISPLAY", ":0"))
XAUTH = os.environ.get("RDX_XAUTHORITY", os.environ.get("XAUTHORITY", str(HOME / ".Xauthority")))
DRY_POWER = os.environ.get("RDX_DRY_POWER") == "1"
DESK_PORT = int(os.environ.get("RDX_DESK_PORT", "5951"))
DESKTOP_IDLE = int(os.environ.get("RDX_DESKTOP_IDLE", "60"))
SESSION_DAYS = 30
VERSION = "1.0.0"

ALLOWED_HOSTS = {
    h.strip().lower()
    for h in os.environ.get("RDX_ALLOWED_HOSTS", "").split(",")
    if h.strip()
}

TRUSTED_PROXIES = {
    p.strip()
    for p in os.environ.get("RDX_TRUSTED_PROXIES", "127.0.0.1,::1").split(",")
    if p.strip()
}

RP_ID = os.environ.get("RDX_RP_ID", "").strip().lower()
RP_ORIGIN = os.environ.get("RDX_RP_ORIGIN", "").strip().rstrip("/")
VNC_SHARED = os.environ.get("RDX_VNC_SHARED", "0") == "1"
NTFY_URL = os.environ.get("RDX_NTFY_URL", "").strip()
ALERT_WEBHOOK = os.environ.get("RDX_ALERT_WEBHOOK", "").strip()

os.umask(0o077)
DATA_DIR.mkdir(parents=True, exist_ok=True)
os.chmod(DATA_DIR, 0o700)

SECRET_FILE = DATA_DIR / "setup-secret"
DB_PATH = DATA_DIR / "remotelydex.db"
HOST_KEY_PATH = DATA_DIR / "host_ed25519.key"
HOST_ECDSA_KEY_PATH = DATA_DIR / "host_ecdsa_p256.key"
TOTP_ENC_KEY_PATH = DATA_DIR / "totp_master.key"
