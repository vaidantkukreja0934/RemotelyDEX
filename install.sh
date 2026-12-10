#!/usr/bin/env bash
# RemotelyDEX v1.0.1 — One-Line Quick Installer & Upgrader
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
#   curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash -s -- --upgrade
# Or inside a cloned repository:
#   bash install.sh
#   bash install.sh --upgrade
#
# Optional environment overrides:
#   RDX_REPO     GitHub repository ("owner/repo") when downloading remotely
#   RDX_VERSION  Release tag (default: "latest")
#   RDX_APP      Install directory (default: ~/.local/share/remotelydex/app)
#   RDX_DATA     Data directory (default: ~/.local/share/remotelydex/data)
#   RDX_PORT     Listening port (default: 8770)
set -euo pipefail

MODE="install"
for arg in "$@"; do
  case "$arg" in
    --upgrade|-u) MODE="upgrade" ;;
    --help|-h)
      echo "RemotelyDEX v1.0.1 Quick Installer"
      echo "Usage: bash install.sh [--upgrade]"
      exit 0
      ;;
  esac
done

# Fail fast (before downloading or touching anything) on unsupported Python.
command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required (Python 3.10 or newer)." >&2; exit 1; }
PY_VER="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null || echo unknown)"
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || { echo "ERROR: Python 3.10 or newer is required (found $PY_VER). Install a newer Python (e.g. sudo apt install python3.10 python3.10-venv) and re-run; nothing was installed." >&2; exit 1; }

SCRIPT_NAME="install-remotelydex.sh"
if [ "$MODE" = "upgrade" ]; then
  SCRIPT_NAME="remotelydex-upgrade.sh"
fi

# 1. If running inside a cloned repo with dist/, execute directly
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || pwd)"
if [ -f "$SCRIPT_DIR/dist/$SCRIPT_NAME" ]; then
  echo "Running local $SCRIPT_NAME..."
  exec bash "$SCRIPT_DIR/dist/$SCRIPT_NAME"
fi

# 2. Otherwise download the release installer from GitHub Releases
REPO="${RDX_REPO:-}"
if [ -z "$REPO" ]; then
  echo "ERROR: RDX_REPO is not set (e.g., export RDX_REPO=vaidantkukreja0934/RemotelyDEX)." >&2
  echo "If you cloned the repository, run: bash dist/$SCRIPT_NAME" >&2
  exit 1
fi

command -v curl >/dev/null 2>&1 || { echo "ERROR: curl is required" >&2; exit 1; }

VER="${RDX_VERSION:-latest}"
if [ "$VER" = "latest" ]; then
  URL="https://github.com/$REPO/releases/latest/download/$SCRIPT_NAME"
else
  URL="https://github.com/$REPO/releases/download/$VER/$SCRIPT_NAME"
fi

TMP_SCRIPT="$(mktemp "${TMPDIR:-/tmp}/rdx-${SCRIPT_NAME}-XXXXXX.sh")"
trap 'rm -f "$TMP_SCRIPT"' EXIT

echo "Downloading RemotelyDEX ($MODE) from $URL..."
curl -fsSL "$URL" -o "$TMP_SCRIPT" || {
  echo "ERROR: Failed to download $URL" >&2
  exit 1
}
chmod +x "$TMP_SCRIPT"
exec bash "$TMP_SCRIPT"
