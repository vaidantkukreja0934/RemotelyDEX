#!/usr/bin/env bash
# RemotelyDEX v1.0.3 — verified one-line installer/upgrader (Linux & macOS)
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
#   curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash -s -- --upgrade
#
# The release ZIP is verified against the release's SHA256SUMS before any
# bundled installer/upgrader is extracted or executed.
set -euo pipefail

REPO="${RDX_REPO:-vaidantkukreja0934/RemotelyDEX}"
REF="${RDX_REF:-v1.0.3}"
MODE="install"
OS_NAME="$(uname -s)"

for arg in "$@"; do
  case "$arg" in
    --upgrade|-u) MODE="upgrade" ;;
    --help|-h)
      echo "RemotelyDEX verified quick installer"
      echo "Usage: bash install.sh [--upgrade]"
      echo "Set RDX_REF to select a published release tag (default: v1.0.3)."
      exit 0
      ;;
    *) echo "ERROR: unknown argument: $arg" >&2; exit 2 ;;
  esac
done

command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required (Python 3.10 or newer)." >&2; exit 1; }
PY_VER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo unknown)"
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || {
  echo "ERROR: Python 3.10 or newer is required (found $PY_VER). Nothing was installed." >&2
  exit 1
}
command -v sha256sum >/dev/null 2>&1 || command -v shasum >/dev/null 2>&1 || {
  echo "ERROR: sha256sum or shasum is required to verify the download." >&2
  exit 1
}

case "$OS_NAME" in
  Linux)
    SCRIPT_NAME="install-remotelydex.sh"
    [ "$MODE" = "upgrade" ] && SCRIPT_NAME="remotelydex-upgrade.sh"
    ;;
  Darwin)
    SCRIPT_NAME="install-remotelydex-macos.sh"
    [ "$MODE" = "upgrade" ] && SCRIPT_NAME="remotelydex-macos-upgrade.sh"
    ;;
  *)
    echo "ERROR: this quick installer supports Linux and macOS only; use the Windows installer on Windows." >&2
    exit 1
    ;;
esac

# When run from a checked-out/extracted source tree, use its bundled script.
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

ARCHIVE_NAME="RemotelyDEX-$REF.zip"
CHECKSUMS_URL="https://github.com/$REPO/releases/download/$REF/SHA256SUMS"
ARCHIVE_URL="https://github.com/$REPO/releases/download/$REF/$ARCHIVE_NAME"

echo "Downloading SHA256SUMS for $REF..."
fetch "$CHECKSUMS_URL" "$TMP_DIR/SHA256SUMS" || {
  echo "ERROR: cannot fetch release SHA256SUMS; refusing to run an unverified installer." >&2
  exit 1
}

echo "Downloading $ARCHIVE_NAME..."
fetch "$ARCHIVE_URL" "$TMP_DIR/$ARCHIVE_NAME" || {
  echo "ERROR: cannot fetch $ARCHIVE_NAME for $REF." >&2
  exit 1
}

echo "Verifying release archive..."
WANT="$(awk -v n="$ARCHIVE_NAME" '$2 == n || $2 == "*"n {print $1; exit}' "$TMP_DIR/SHA256SUMS")"
[ -n "$WANT" ] || {
  echo "ERROR: $ARCHIVE_NAME is not listed in SHA256SUMS for $REF; refusing to continue." >&2
  exit 1
}
if command -v sha256sum >/dev/null 2>&1; then
  GOT="$(sha256sum "$TMP_DIR/$ARCHIVE_NAME" | cut -d' ' -f1)"
else
  GOT="$(shasum -a 256 "$TMP_DIR/$ARCHIVE_NAME" | cut -d' ' -f1)"
fi
[ "$GOT" = "$WANT" ] || {
  echo "ERROR: release archive checksum mismatch; refusing to continue." >&2
  exit 1
}
echo "Release archive checksum verified."

# Extract only the requested script from the verified ZIP. Do not unpack
# arbitrary archive paths, and reject missing or ambiguous matching entries.
python3 - "$TMP_DIR/$ARCHIVE_NAME" "$TMP_DIR/$SCRIPT_NAME" "$SCRIPT_NAME" <<'PY'
import pathlib
import sys
import zipfile

archive, destination, script_name = sys.argv[1:]
suffix = f"dist/{script_name}"
with zipfile.ZipFile(archive) as zf:
    matches = [
        info for info in zf.infolist()
        if not info.is_dir() and info.filename.replace("\\", "/").endswith(suffix)
    ]
    if len(matches) != 1:
        raise SystemExit(
            f"ERROR: expected exactly one dist/{script_name} in verified release ZIP; found {len(matches)}."
        )
    info = matches[0]
    if info.flag_bits & 0x1:
        raise SystemExit("ERROR: encrypted installer entry is not supported.")
    data = zf.read(info)
    if not data.startswith(b"#!") or b"RemotelyDEX" not in data[:4096]:
        raise SystemExit("ERROR: extracted installer script failed its basic content check.")
pathlib.Path(destination).write_bytes(data)
PY

chmod 700 "$TMP_DIR/$SCRIPT_NAME"
echo "Starting verified $MODE script..."
bash "$TMP_DIR/$SCRIPT_NAME"
