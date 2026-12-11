# RemotelyDEX v1.0.4 — Feature Matrix

| Category | Feature | Implementation Details |
|---|---|---|
| 🔐 **Authentication** | First-run `setup-secret` gating | Atomic `0600` secret deleted immediately after owner account creation |
| 🔐 **Authentication** | Password hashing & rate limiting | `scrypt` (`N=32768`), constant-time verification, SQLite-persisted `rate_limits` |
| 🔐 **Authentication** | TOTP MFA & recovery codes | RFC 6238 TOTP encrypted at rest (`totp_master.key`), replay protection, 8 backup codes |
| 🔐 **Authentication** | Passkeys / WebAuthn | ECDSA P-256, Ed25519 & RS256 credential support with strict `Host`/`Origin` validation |
| 🔐 **Authentication** | Sessions & trusted devices | SHA-256 token storage, `session_epoch` rotation, login history, `ntfy`/webhook alerts |
| 🔒 **Zero-Trust Relay** | Authenticated E2EE tunnel | Ed25519 (`#fp=`) + ECDSA P-256 (`#ecfp=`) pinning, ECDH P-256, HKDF-SHA256, AES-256-GCM |
| 🔒 **Zero-Trust Relay** | Standalone relay server | Zero-knowledge WebSocket relay (`src/relay/relay_server.py`) with pinned host keys & single-use tickets |
| 🔒 **Zero-Trust Relay** | Private VPN compatibility | Non-intrusive Tailscale/WireGuard detection; Public Access is OFF by default |
| 🖥️ **Remote Desktop** | Cross-platform desktop streaming | `x11vnc` on Linux; built-in `NativeRfbServer` (RFB 3.8) on Windows & macOS; `noVNC` in browser |
| 🖥️ **Remote Desktop** | Host-enforced `RfbClientFilter` | Drops unauthorized input, clipboard, and resize frames when `View-Only` or `Desktop Lock` is active |
| 🖥️ **Remote Desktop** | Approval gate & adaptive quality | Optional owner approval prompt; `Low` / `Balanced` / `High` profiles; multi-monitor & cursor modes |
| 💻 **Web Terminal** | Persistent multi-tab PTY/ConPTY | `xterm.js` over authenticated WebSockets with lowest-available tab numbering (`bash 1`, `bash 2`, ...) |
| 💻 **Web Terminal** | Session & lockdown enforcement | Active terminal WebSockets close immediately (`4401`) on session revocation or emergency lockdown |
| 📊 **System & UI** | Live telemetry & diagnostics | Parallel `/api/ping` + `/api/system` polling with non-destructive in-place DOM updates |
| 📊 **System & UI** | Quick actions & power controls | Instant `Mute/Unmute` cache invalidation, `Lock`, and password + token-confirmed `Sleep`/`Restart`/`Shut down` |
| 🎨 **PWA & Theming** | Liquid Glass UI & custom wallpapers | Dark/Light/Auto themes, custom accent colors, SVG presets, and uploaded wallpapers (with automatic photo optimization) |
| 📦 **Deployment** | Transactional installer & upgrader | Isolated `venv`, SHA-256 verified upgrades, WAL-safe SQLite backups, and automatic rollback on health failure |
