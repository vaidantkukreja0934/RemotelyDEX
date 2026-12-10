# Changelog

## v1.0.1 — RemotelyDEX v1.0.1 (installer preflight & diagnostics fix)

- **Installer preflight fixed:** both `install-remotelydex.sh` and `remotelydex-upgrade.sh` now verify Python >= 3.10 (fresh installs also verify `python3-venv`/ensurepip) *before* creating or modifying any installation directory, with a clear error and distro install hint — a failed preflight leaves nothing partially installed. The upgrader also checks an existing venv's Python before changing files. (v1.0.0's installer checked >= 3.9 too late, after copying files, and then failed inside pip; 3.9 is not supported because pinned FastAPI requires >= 3.10.)
- **Desktop-session diagnostics:** `/api/diagnostics` now reports structured `desktop_session` info (session type, X11 availability, capture support, plain-English guidance), and Wayland desktop-start failures explain the X11-session fix instead of failing silently.
- **One-line installer fixed end-to-end:** the v1.0.1 release also ships `install-remotelydex.sh` / `remotelydex-upgrade.sh` as release assets, so `install.sh`'s remote-download path works (v1.0.0's release lacked them).
- Version metadata bumped to 1.0.1 across server, relay, web UI, installers, docs and preview. The v1.0.0 release and its assets are unchanged.

## v1.0.0 — RemotelyDEX v1.0.0 (initial stable release)

First stable public release.

- Self-hosted remote desktop (`x11vnc` + noVNC) with host-enforced view-only/lock controls and optional connection approval.
- Real PTY web terminal (`xterm.js`) over authenticated WebSockets.
- Optional zero-trust end-to-end encrypted relay (Ed25519/ECDSA host identity, ECDH P-256, HKDF-SHA256, AES-256-GCM); disabled by default — Tailscale/private LAN access works independently.
- Authentication with scrypt password hashing, TOTP MFA, recovery codes, and WebAuthn passkeys; one-time first-run setup code.
- Live system monitoring, diagnostics, security checkup, emergency lockdown, and power controls.
- Transactional installer and fail-closed in-place upgrader with backup and automatic rollback.
- Interactive static UI preview (`preview/index.html`, also published via GitHub Pages) and sample screenshots in `docs/screenshots/`.

See [README.md](README.md) and [docs/INSTALL.md](docs/INSTALL.md) for installation and first-time setup.
