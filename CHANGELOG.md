# Changelog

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
