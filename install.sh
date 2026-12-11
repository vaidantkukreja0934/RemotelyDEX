#!/usr/bin/env bash
# RemotelyDEX v1.0.3 — One-Line Quick Installer & Upgrader (Linux & macOS)
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/v1.0.3/install.sh | bash
#   curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/v1.0.3/install.sh | bash -s -- --upgrade
# Windows users: run dist\install-remotelydex.ps1 in PowerShell.
#
# The requested tag and its SHA256SUMS release asset are verified before any
# script runs. There is no silent fallback to an unverified moving branch.
set -euo pipefail

REPO="${RDX_REPO:-vaidantkukreja0934/RemotelyDEX}"
REF="${RDX_REF:-v1.0.3}"
MODE="install"
OS_NAME="$(uname -s)"

for arg in "$@"; do
  case "$arg" in
    --upgrade|-u) MODE="upgrade" ;;
    --help|-h)
      echo "RemotelyDEX v1.0.3 Quick Installer"
      echo "Usage: bash install.sh [--upgrade]"
      echo "Set RDX_REF to install a different published tag (default: v1.0.3)."
      exit 0
      ;;
  esac
done

command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required (Python 3.10 or newer)." >&2; exit 1; }
PY_VER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo unknown)"
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || { echo "ERROR: Python 3.10 or newer is required (found $PY_VER). Nothing was installed." >&2; exit 1; }
command -v sha256sum >/dev/null 2>&1 || command -v shasum >/dev/null 2>&1 || { echo "ERROR: sha256sum or shasum is required to verify the download." >&2; exit 1; }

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

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/rdx-install-XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

fetch() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$1" -o "$2"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$2" "$1"
  else
    echo "ERROR: curl or wget is required to download RemotelyDEX." >&2
    exit 1
  fi
}

CHECKSUMS_URL="https://github.com/$REPO/releases/download/$REF/SHA256SUMS"
echo "Downloading SHA256SUMS for $REF..."
fetch "$CHECKSUMS_URL" "$TMP_DIR/SHA256SUMS" || {
  echo "ERROR: cannot fetch $CHECKSUMS_URL — refusing to install an unverified download." >&2
  exit 1
}

verify() {
  local file="$1" name="$2" want got
  want="$(awk -v n="$name" '$2 == n || $2 == "*"n {print $1; exit}' "$TMP_DIR/SHA256SUMS")"
  [ -n "$want" ] || { echo "ERROR: $name is not listed in SHA256SUMS for $REF." >&2; exit 1; }
  if command -v sha256sum >/dev/null 2>&1; then
    got="$(sha256sum "$file" | cut -d' ' -f1)"
  else
    got="$(shasum -a 256 "$file" | cut -d' ' -f1)"
  fi
  [ "$got" = "$want" ] || { echo "ERROR: checksum mismatch for $name." >&2; exit 1; }
}

if [ "$OS_NAME" = "Darwin" ]; then
  TAR_NAME="RemotelyDEX-$REF.tar.gz"
  TAR_URL="https://github.com/$REPO/releases/download/$REF/$TAR_NAME"
  echo "Downloading $TAR_NAME..."
  fetch "$TAR_URL" "$TMP_DIR/$TAR_NAME"
  verify "$TMP_DIR/$TAR_NAME" "$TAR_NAME"
  tar -xzf "$TMP_DIR/$TAR_NAME" -C "$TMP_DIR"
  EXTRACTED="$(find "$TMP_DIR" -maxdepth 1 -mindepth 1 -type d -name 'RemotelyDEX*' | head -n 1)"
  [ -n "$EXTRACTED" ] || { echo "ERROR: source archive did not contain RemotelyDEX." >&2; exit 1; }
  exec bash "$EXTRACTED/dist/$SCRIPT_NAME"
fi

RAW_URL="https://raw.githubusercontent.com/$REPO/$REF/dist/$SCRIPT_NAME"
echo "Downloading $SCRIPT_NAME from $REPO ($REF)..."
fetch "$RAW_URL" "$TMP_DIR/$SCRIPT_NAME"
verify "$TMP_DIR/$SCRIPT_NAME" "$SCRIPT_NAME"
chmod +x "$TMP_DIR/$SCRIPT_NAME"
exec bash "$TMP_DIR/$SCRIPT_NAME"
