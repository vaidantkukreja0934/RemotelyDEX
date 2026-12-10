<p align="center">
  <img src="src/web/assets/brand/brand-dark.svg" width="84" height="84" alt="RemotelyDEX Logo" />
</p>

<h1 align="center">RemotelyDEX v1.0.1 🚀</h1>

<p align="center">
  <strong>Fast, self-hosted, zero-trust remote desktop, terminal &amp; system control centre for Linux — built for desktop, iPad, and mobile PWAs.</strong>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/E2EE-Ed25519%20%2B%20AES--256--GCM-2ea44f.svg" alt="Zero-Trust E2EE" />
  <img src="https://img.shields.io/badge/PWA-iPhone%20%C2%B7%20iPad%20%C2%B7%20Desktop-7c3aed.svg" alt="PWA Ready" />
</p>

---

**RemotelyDEX** lets you access and manage your Linux machine from anywhere—over **Tailscale / private LAN** or via an optional **Zero-Trust End-to-End Encrypted (E2EE) Relay**—with a glassmorphic UI, full remote desktop (`x11vnc` + noVNC), PTY web terminal (`xterm.js`), live telemetry, host-enforced security controls, and one-command installation. ✨

---

## 🔗 Links & Downloads

- **Live Preview:** https://vaidantkukreja0934.github.io/RemotelyDEX/
- **Latest Release:** https://github.com/vaidantkukreja0934/RemotelyDEX/releases/latest
- **Download v1.0.1 ZIP:** https://github.com/vaidantkukreja0934/RemotelyDEX/releases/download/v1.0.1/RemotelyDEX-v1.0.1-final.zip
- **Installation Guide:** [docs/INSTALL.md](docs/INSTALL.md)
- **Source Code:** https://github.com/vaidantkukreja0934/RemotelyDEX
- **Issues & Bug Reports:** https://github.com/vaidantkukreja0934/RemotelyDEX/issues

### Verify your download (SHA-256)

```text
fdeeb605254e008ad2054784fdfb0468354294b85a962d4b6c7f62e4109f5b38  RemotelyDEX-v1.0.1-final.zip
```

Run `sha256sum RemotelyDEX-v1.0.1-final.zip` and compare — the same checksum is published with the release in `SHA256SUMS`.

---

## ⚡ Quick Install (1 Command!)

### Option A — One-liner from GitHub Releases
```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | RDX_REPO="vaidantkukreja0934/RemotelyDEX" bash
```

### Option B — From a cloned repo or release archive
```bash
git clone https://github.com/vaidantkukreja0934/RemotelyDEX.git
cd RemotelyDEX
bash install.sh
```
*(Or run the standalone self-extracting installer directly: `bash dist/install-remotelydex.sh`)*

On first run, the installer creates an isolated Python `venv`, configures the `remotelydex` systemd user service on `http://127.0.0.1:8770`, initializes the SQLite database, and prints your **one-time setup code**! 🔐

### 🔄 Safe In-Place Upgrade (With Automatic Rollback)
```bash
bash dist/remotelydex-upgrade.sh
```
Upgrades verify every file's SHA-256 hash, back up your previous app and SQLite database (`WAL`-safe), preserve all accounts/keys/settings, and automatically roll back if the post-upgrade health check fails. 🛡️

---

## 👀 Live Interactive Preview & Screenshots

Want to explore the interface before installing? Try the **[live interactive preview](https://vaidantkukreja0934.github.io/RemotelyDEX/)** in your browser (a static interface preview — controls are simulated and not connected to a real computer), or open **[`preview/RemotelyDEX-Preview.html`](preview/RemotelyDEX-Preview.html)** directly for the same preview offline!

### Desktop Dark & Light Themes
| Dark Glass Overview | Light Glass Overview |
|---|---|
| ![Desktop Dark Overview](docs/screenshots/desktop-dark.png) | ![Desktop Light Overview](docs/screenshots/desktop-light.png) |

### Mobile & PWA Layout
<p align="center">
  <img src="docs/screenshots/mobile-overview.png" width="320" alt="Mobile Overview" />
</p>

*(Sample UI renders generated for documentation; live X11 desktop streaming requires an X11 session on the target Linux host.)*

---

## ✨ Key Features

- 🖥️ **Remote Desktop (`x11vnc` + noVNC)**
  - Adaptive quality profiles (`Low`, `Balanced`, `High`), multi-monitor switcher, and configurable cursor mode (`most`, `arrow`, `none`).
  - **Host-enforced `RfbClientFilter`**: drops unauthorized keyboard, pointer, and clipboard events when `View-Only` or `Desktop Lock` is active.
  - **Server-side Connection Approval**: optionally require host-owner approval before a remote desktop session starts, with live browser pending/approved/rejected/cancel handling.
  - Mobile & tablet friendly: pinch-to-zoom, trackpad mode, collapsible on-screen shortcut bar, and Wake Lock support.
- 💻 **Real PTY Web Terminal (`xterm.js`)**
  - Full interactive shell sessions over authenticated WebSockets, resizable in real time, and immediately terminated on session revocation or emergency lockdown.
- 🔒 **Zero-Trust End-to-End Encrypted Relay (Optional Public Access)**
  - Disabled by default; keeps Tailscale/private VPN setups untouched.
  - Host identity pinned via **Ed25519** (`#fp=`) + **ECDSA P-256** (`#ecfp=`) with Ed25519 binding signature, ephemeral **ECDH P-256** key exchange, **HKDF-SHA256**, and **AES-256-GCM** with anti-replay sequence numbers.
  - Browser computes the **6-digit SAS** locally from the shared secret and rejects unpinned first-time relay pairing or key changes.
  - The relay server (`src/relay/relay_server.py`) never sees plaintext credentials, keystrokes, or screen pixels.
- 🛡️ **Defense-in-Depth Authentication & Security**
  - First-run `setup-secret` (`0600`, deleted after owner creation).
  - `scrypt` password hashing, persistent SQLite-backed rate limiting, CSRF + strict `Origin` + dynamic CSP `connect-src`.
  - **TOTP MFA** (encrypted at rest via `totp_master.key`), single-use recovery codes, and **Passkeys / WebAuthn**.
  - **Security Checkup** (7 live checks), **Emergency Lockdown**, new-device & failed-login alerts (`ntfy` / webhook), and WAL-safe SQLite database download/backup.
- 📊 **System Monitoring, Shortcuts & Power Controls**
  - Live CPU, memory, network, disk, service status, diagnostics, benchmark runner (`/api/performance/test`), app shortcuts, and password + token-confirmed power actions.

---

## 📂 Repository Layout

```text
.
├── install.sh                    # One-line GitHub bootstrap installer (--upgrade supported)
├── LICENSE                       # MIT License
├── README.md                     # You are here!
├── requirements.txt              # Pinned Python dependencies
├── dist/
│   ├── install-remotelydex.sh    # Self-extracting transactional installer
│   └── remotelydex-upgrade.sh    # Fail-closed upgrader with WAL backup & rollback
├── preview/
│   └── RemotelyDEX-Preview.html  # Interactive offline UI preview
├── docs/
│   ├── ARCHITECTURE.md
│   ├── FEATURE-COMPLETION.md
│   ├── INSTALL.md
│   ├── KNOWN-LIMITATIONS.md
│   ├── PERFORMANCE-REPORT.md
│   ├── SECURITY-THREAT-MODEL.md
│   ├── sudoers-power.example
│   └── screenshots/              # Sample UI screenshots
├── src/
│   ├── server/                   # FastAPI backend, E2EE, DB, desktop/RFB filter, terminal
│   ├── relay/                    # Standalone zero-trust WebSocket relay server
│   └── web/                      # Frontend PWA (HTML/CSS/JS, official SVGs, noVNC, xterm.js)
├── tests/                        # 6 automated test suites (171 checks)
└── tools/                        # Installer/upgrader builders, icon renderer, owner recovery
```

---

## 📋 Requirements & Honest Notes

- **OS**: Linux host (Ubuntu, Linux Mint, Debian, etc.) with **Python 3.10+** and `python3-venv`.
- **Remote Desktop**: Active **X11** desktop session + `x11vnc` (pure Wayland capture is not supported).
- **Passkeys (WebAuthn)**: Requires HTTPS (or `localhost`) and `RDX_RP_ID` / `RDX_RP_ORIGIN` (or `RDX_ALLOWED_HOSTS`).
- **TLS**: Use Tailscale, a TLS reverse proxy (Caddy/Nginx), or the E2EE relay when connecting over untrusted networks.

---

## 🧪 Running the Automated Test Suite

```bash
export RDX_OFFLINE_TEST=1
for t in tests/test_*.py; do
  python3 "$t"
done
```

---

## 📄 License

Released under the **[MIT License](LICENSE)**.
