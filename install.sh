#!/usr/bin/env bash
# RemotelyDEX v1.0.4 — One-Line Quick Installer & Upgrader (Linux & macOS)
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
#   curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash -s -- --upgrade
# Windows users: run dist\install-remotelydex.ps1 in PowerShell.
set -euo pipefail

REPO="${RDX_REPO:-vaidantkukreja0934/RemotelyDEX}"
BRANCH="${RDX_BRANCH:-main}"
MODE="install"
OS_NAME="$(uname -s)"

for arg in "$@"; do
  case "$arg" in
    --upgrade|-u) MODE="upgrade" ;;
    --help|-h)
      echo "RemotelyDEX v1.0.4 Quick Installer"
      echo "Usage: bash install.sh [--upgrade]"
      exit 0
      ;;
  esac
done

command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required (Python 3.10 or newer)." >&2; exit 1; }
PY_VER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo unknown)"
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || { echo "ERROR: Python 3.10 or newer is required (found $PY_VER). Nothing was installed." >&2; exit 1; }

if [ "$OS_NAME" = "Darwin" ]; then
  SCRIPT_NAME="install-remotelydex-macos.sh"
  [ "$MODE" = "upgrade" ] && SCRIPT_NAME="remotelydex-macos-upgrade.sh"
else
  SCRIPT_NAME="install-remotelydex.sh"
  [ "$MODE" = "upgrade" ] && SCRIPT_NAME="remotelydex-upgrade.sh"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || pwd)"
if [ -f "$SCRIPT_DIR/dist/$SCRIPT_NAME" ]; then
  exec bash "$SCRIPT_DIR/dist/$SCRIPT_NAME"
fi

if [ "$OS_NAME" = "Darwin" ]; then
  # macOS installer needs src/ alongside dist/, so clone or download tarball
  TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/rdx-macos-XXXXXX")"
  trap 'rm -rf "$TMP_DIR"' EXIT
  TAR_URL="https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz"
  echo "Downloading RemotelyDEX ($BRANCH) for macOS..."
  curl -fsSL "$TAR_URL" | tar -xz -C "$TMP_DIR"
  EXTRACTED="$(find "$TMP_DIR" -maxdepth 1 -mindepth 1 -type d | head -n 1)"
  exec bash "$EXTRACTED/dist/$SCRIPT_NAME"
fi

TMP_SCRIPT="$(mktemp "${TMPDIR:-/tmp}/rdx-$MODE-XXXXXX.sh")"
trap 'rm -f "$TMP_SCRIPT"' EXIT

RAW_URL="https://raw.githubusercontent.com/$REPO/$BRANCH/dist/$SCRIPT_NAME"
echo "Downloading $SCRIPT_NAME from $REPO ($BRANCH)..."
if command -v curl >/dev/null 2>&1; then
  curl -fsSL "$RAW_URL" -o "$TMP_SCRIPT"
elif command -v wget >/dev/null 2>&1; then
  wget -qO "$TMP_SCRIPT" "$RAW_URL"
else
  echo "ERROR: curl or wget is required to download RemotelyDEX." >&2
  exit 1
fi

chmod +x "$TMP_SCRIPT"
exec bash "$TMP_SCRIPT"
