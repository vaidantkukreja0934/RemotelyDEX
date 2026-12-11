# Changelog

## [1.0.3] - 2026-12-11

### Fixed
- **Remote Desktop Reliability**: Prevented `render()` from destroying `#w-rd` / `#w-tm` and leaking orphaned `RFB` WebSockets on view switches, window resizes, or toolbar settings changes (`rdqual`, `rdpad`, `rdzoom`, `rdvo`). Added handshake timeout, stale-socket detection on `visibilitychange`, and clean `asyncio.gather` task teardown in `/ws/vnc/desktop`.
- **Live UI State Synchronization**: Removed the `mainIn.children.length > 0` early-return blocker in `refreshData()`, added monotonic `_refreshSeq` to prevent stale responses from overwriting newer state, returned authoritative `audio` state from `POST /api/action/mute`, and added `syncQuickActions()` so Mute/Unmute and Overview/Monitoring states update immediately without a manual browser refresh.
- **Custom Wallpaper Upload**: Fixed `r.v` vs `r.ts` mismatch in `PUT /api/wallpaper`, added support for JPEG, PNG, and WebP (both raw body and `multipart/form-data`) with magic-byte validation and atomic `0600` writes, sniffed exact `Content-Type` on `GET /api/wallpaper`, added upload loading state, and persisted `prefs` immediately on upload/remove.
- **Wallpaper Loading & Visual Glitches**: Replaced `transition: background-image` with `.wpi.ready` opacity reveal, preloaded/decoded custom wallpapers before swapping `--wp` with `_wpTok` race protection, kept `.bgs.wpi` persistent across renders, and applied theme variables at the start of `boot()`.

All notable changes to RemotelyDEX are documented in this file.

## [1.0.2] - 2026-12-10 (Release Candidate)

### Added
- **Cross-Platform OS Adapter Layer (`src/server/os_adapters/`)**: Shared core backend with dedicated native adapters for **Linux** (`linux.py`), **Windows** (`windows.py`), and **macOS** (`macos.py`).
- **Native Windows & macOS Remote Desktop Bridge (`src/server/rfb_native.py`)**: Pure-Python RFB 3.8 server with DES VNC authentication, Raw/Zlib encoding, and native screen capture/input (Win32 GDI + `mouse_event`/`keybd_event` on Windows; CoreGraphics `CGDisplayCreateImage` + `CGEventPost` on macOS), preserving the existing noVNC, `RfbClientFilter` view-only/idle-lock, approval, and E2EE relay pipeline.
- **Native Cross-Platform Terminal (`src/server/terminal.py`)**: Preserves POSIX PTY on Linux (`/bin/bash`) and macOS (`/bin/zsh` + `lsof` cwd), and adds Windows ConPTY (`pywinpty`) with PowerShell/cmd pipe fallback.
- **Windows & macOS Installers & Upgraders**:
  - `dist/install-remotelydex.ps1` & `dist/remotelydex-upgrade.ps1` (isolated venv, ACL hardening, Scheduled Task `RemotelyDEX`, transactional rollback).
  - `dist/install-remotelydex-macos.sh` & `dist/remotelydex-macos-upgrade.sh` (isolated venv, `com.remotelydex.server` LaunchAgent, transactional rollback).
  - Updated `install.sh` to auto-detect Linux vs. macOS (`Darwin`).
- **Cross-Platform CI & Tests**: Added `.github/workflows/ci.yml` targeting `ubuntu-latest`, `windows-latest`, and `macos-latest`, plus `tests/test_cross_platform.py`.

### Changed
- Bumped release version to `1.0.2` across server, relay, frontend About screen, preview, and installers.
- Preserved all v1.0.1 Linux functionality, Nemo-style desktop experience, authentication, MFA/Passkeys, E2EE relay, and database/account compatibility.

## [1.0.1] - 2026-12-10

### Added
- Python >= 3.10 preflight checks (`venv`, `ensurepip`) in `install-remotelydex.sh`, `remotelydex-upgrade.sh`, and `install.sh` before creating or modifying installation directories.
- Structured `desktop_session` diagnostics (`/api/diagnostics`) with clear X11/Wayland guidance.
- GitHub Pages preview workflow (`.github/workflows/pages.yml`).

## [1.0.0] - 2026-12-10

### Added
- Initial public open-source release under the MIT License.
- Self-hosted browser-accessible Linux remote desktop (`x11vnc` + `noVNC`), web terminal (`xterm.js`), system monitoring, MFA/Passkeys, and optional zero-trust E2EE relay.
