<p align="center">
  <img src="src/web/assets/brand/brand-dark.svg" width="84" height="84" alt="RemotelyDEX Logo" />
</p>

<h1 align="center">RemotelyDEX v1.0.2 🚀</h1>

<p align="center">
  <strong>Fast, self-hosted, zero-trust remote desktop, terminal &amp; system control centre for Linux, Windows &amp; macOS — built for desktop, iPad, and mobile PWAs.</strong>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Platforms-Linux%20%C2%B7%20Windows%20%C2%B7%20macOS-0ea5e9.svg" alt="Linux, Windows, macOS" />
  <img src="https://img.shields.io/badge/E2EE-Ed25519%20%2B%20AES--256--GCM-2ea44f.svg" alt="Zero-Trust E2EE" />
  <img src="https://img.shields.io/badge/PWA-iPhone%20%C2%B7%20iPad%20%C2%B7%20Desktop-7c3aed.svg" alt="PWA Ready" />
</p>

---

**RemotelyDEX** lets you access and manage your computer from anywhere—over **Tailscale / private LAN** or via an optional **Zero-Trust End-to-End Encrypted (E2EE) Relay**—with a glassmorphic UI, remote desktop (`x11vnc` on Linux, Native RFB 3.8 server on Windows/macOS, and `noVNC` in the browser), interactive web terminal (`xterm.js`), live telemetry, host-enforced security controls, and one-command installation. ✨

---

## 🖥️ Platform Support & Testing

| Platform | Support Status | Automated Tests / CI Status | Physical Hardware Testing |
|---|---|---|---|
| **Linux** | Existing supported platform (`x11vnc` + PTY + `systemd`) | 7 automated test suites (**215/215 checks passed**, incl. installer/upgrade/rollback 16/16); [GitHub Actions](https://github.com/vaidantkukreja0934/RemotelyDEX/actions/workflows/ci.yml) Linux job passed | Passed on Linux CI and in local Linux Mint test runs for v1.0.2; broader physical-device matrix still pending |
| **Windows** | Native host implementation included (GDI capture, `SendInput` input, Native RFB 3.8, ConPTY/PowerShell, `.ps1` installer/upgrader) | [GitHub Actions](https://github.com/vaidantkukreja0934/RemotelyDEX/actions/workflows/ci.yml) Windows job passed (**191 checks passed**; 3 mock-x11vnc relay checks SKIPped on the native RFB backend, setup-secret 0600 mode check SKIPped as non-POSIX) | **Not yet completed** |
| **macOS** | Native host implementation included (CoreGraphics capture, `CGEvent` input, Native RFB 3.8, PTY terminal, macOS `.sh` installer/upgrader) | [GitHub Actions](https://github.com/vaidantkukreja0934/RemotelyDEX/actions/workflows/ci.yml) macOS job passed (**191 checks passed**; 3 mock-x11vnc relay checks SKIPped on the native RFB backend) | **Not yet completed** |

> **Important Disclosure:**
> Windows and macOS native support is included, but physical-device testing on Windows and macOS hardware has not yet been completed. Automated CI testing is not a substitute for testing on real devices. Compatibility, desktop capture, input handling, permissions and platform-specific behavior should be considered pending physical validation.

---

## ⚡ Quick Install

### Linux (1-Command Bootstrap)
```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
```
*(Or from a cloned repo / release archive: `bash install.sh` or `bash dist/install-remotelydex.sh`)*

### Windows (PowerShell)
```powershell
powershell -ExecutionPolicy Bypass -File dist\install-remotelydex.ps1
```
*(Upgrade: `powershell -ExecutionPolicy Bypass -File dist\remotelydex-upgrade.ps1`)*

### macOS (Terminal)
```bash
bash dist/install-remotelydex-macos.sh
```
*(Upgrade: `bash dist/remotelydex-macos-upgrade.sh`)*

On first run, the installer creates an isolated Python `venv`, configures the local service on `http://127.0.0.1:8770`, initializes the SQLite database, and prints your **one-time setup code**! 🔐

### 🔄 Safe In-Place Upgrade (With Automatic Rollback)
```bash
bash dist/remotelydex-upgrade.sh
```
Upgrades verify every file's SHA-256 hash, back up your previous app and SQLite database (`WAL`-safe), preserve all accounts/keys/settings, and automatically roll back if the post-upgrade health check fails. 🛡️

---

## 👀 Live Interactive Preview & Screenshots

Want to explore the interface before installing? Open **[`preview/RemotelyDEX-Preview.html`](preview/RemotelyDEX-Preview.html)** directly in any browser for a full interactive UI preview!

### Desktop Dark & Light Themes
| Dark Glass Overview | Light Glass Overview |
|---|---|
| ![Desktop Dark Overview](docs/screenshots/desktop-dark.png) | ![Desktop Light Overview](docs/screenshots/desktop-light.png) |

### Mobile & PWA Layout
<p align="center">
  <img src="docs/screenshots/mobile-overview.png" width="320" alt="Mobile Overview" />
</p>

*(Sample UI renders generated for documentation; live X11 desktop streaming on Linux requires an active X11 session.)*

---

## ✨ Key Features

- 🖥️ **Cross-Platform Remote Desktop (`noVNC` + `x11vnc` / Native RFB 3.8)**
  - Adaptive quality profiles (`Low`, `Balanced`, `High`), multi-monitor switcher, and configurable cursor mode (`most`, `arrow`, `none`).
  - **Host-enforced `RfbClientFilter`**: drops unauthorized keyboard, pointer, and clipboard events when `View-Only` or `Desktop Lock` is active.
  - **Server-side Connection Approval**: optionally require host-owner approval before a remote desktop session starts, with live browser pending/approved/rejected/cancel handling.
  - Mobile & tablet friendly: pinch-to-zoom, trackpad mode, collapsible on-screen shortcut bar, and Wake Lock support.
- 💻 **Interactive Web Terminal (`xterm.js`)**
  - Full interactive shell sessions over authenticated WebSockets (POSIX PTY on Linux/macOS, ConPTY/PowerShell on Windows), resizable in real time, and immediately terminated on session revocation or emergency lockdown.
- 🔒 **Zero-Trust End-to-End Encrypted Relay (Optional Public Access)**
  - Disabled by default; keeps Tailscale/private VPN setups untouched.
  - Host identity pinned via **Ed25519** (`#fp=`) + **ECDSA P-256** (`#ecfp=`) with Ed25519 binding signature, ephemeral **ECDH P-256** key exchange, **HKDF-SHA256**, and **AES-256-GCM** with anti-replay sequence numbers.
  - Browser computes the **6-digit SAS** locally from the shared secret and rejects unpinned first-time relay pairing or key changes.
  - The relay server (`src/relay/relay_server.py`) never sees plaintext credentials, keystrokes, or screen pixels.
- 🛡️ **Defense-in-Depth Authentication & Security**
  - First-run `setup-secret` (`0600` / restricted ACL, deleted after owner creation).
  - `scrypt` password hashing, persistent SQLite-backed rate limiting, CSRF + strict `Origin` + dynamic CSP `connect-src`.
  - **TOTP MFA** (encrypted at rest via `totp_master.key`), single-use recovery codes, and **Passkeys / WebAuthn**.
  - **Security Checkup** (7 live checks), **Emergency Lockdown**, new-device & failed-login alerts (`ntfy` / webhook), and WAL-safe SQLite database download/backup.
- 📊 **System Monitoring, Shortcuts & Power Controls**
  - Live CPU, memory, network, disk, service status, diagnostics, benchmark runner (`/api/performance/test`), app shortcuts, and password + token-confirmed power actions.

---

## 📂 Repository Layout

```text
.
├── install.sh                       # One-line GitHub bootstrap installer (--upgrade supported)
├── LICENSE                          # MIT License
├── README.md                        # You are here!
├── requirements.txt                 # Pinned Python dependencies
├── dist/
│   ├── install-remotelydex.sh       # Linux self-extracting transactional installer
│   ├── remotelydex-upgrade.sh       # Linux fail-closed upgrader with WAL backup & rollback
│   ├── install-remotelydex.ps1      # Windows PowerShell installer
│   ├── remotelydex-upgrade.ps1      # Windows PowerShell upgrader with rollback
│   ├── install-remotelydex-macos.sh # macOS installer (LaunchAgent)
│   └── remotelydex-macos-upgrade.sh # macOS upgrader with rollback
├── preview/
│   └── RemotelyDEX-Preview.html     # Interactive offline UI preview
├── docs/
│   ├── ARCHITECTURE.md
│   ├── FEATURE-COMPLETION.md
│   ├── INSTALL.md
│   ├── KNOWN-LIMITATIONS.md
│   ├── PERFORMANCE-REPORT.md
│   ├── SECURITY-THREAT-MODEL.md
│   ├── sudoers-power.example
│   └── screenshots/                 # Sample UI screenshots
├── src/
│   ├── server/                      # FastAPI backend, OS adapters, Native RFB, E2EE, terminal
│   ├── relay/                       # Standalone zero-trust WebSocket relay server
│   └── web/                         # Frontend PWA (HTML/CSS/JS, official SVGs, noVNC, xterm.js)
├── tests/                           # 7 automated test suites (210 checks)
└── tools/                           # Installer/upgrader builders, icon renderer, owner recovery
```

---

## 📋 Requirements & Honest Notes

- **OS**: Linux (Ubuntu, Linux Mint, Debian, etc.), Windows 10/11, or macOS with **Python 3.10+**.
- **Remote Desktop**:
  - **Linux**: Active **X11** desktop session + `x11vnc` (pure Wayland capture is not supported).
  - **Windows / macOS**: Built-in `NativeRfbServer` bound to `127.0.0.1` (macOS requires Screen Recording and Accessibility permissions; Windows secure desktop/UAC screens are inaccessible from standard user-session GDI capture).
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
