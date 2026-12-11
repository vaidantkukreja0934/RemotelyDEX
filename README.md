<p align="center">
  <img src="src/web/assets/brand/brand-dark.svg" width="84" height="84" alt="RemotelyDEX Logo" />
</p>

<h1 align="center">RemotelyDEX v1.0.4 🚀</h1>

<p align="center">
  <strong>Self-hosted, zero-trust remote desktop, multi-tab terminal &amp; system control center for Linux, Windows &amp; macOS — designed for desktop, iPad, and mobile PWAs.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Version-v1.0.4-4d8dff.svg" alt="Version v1.0.4" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Platforms-Linux%20%C2%B7%20Windows%20%C2%B7%20macOS-0ea5e9.svg" alt="Linux, Windows, macOS" />
  <img src="https://img.shields.io/badge/E2EE-Ed25519%20%2B%20AES--256--GCM-2ea44f.svg" alt="Zero-Trust E2EE" />
  <img src="https://img.shields.io/badge/PWA-iPhone%20%C2%B7%20iPad%20%C2%B7%20Desktop-7c3aed.svg" alt="PWA Ready" />
</p>

---

**RemotelyDEX** lets you control your computer from any modern browser—over **Tailscale / private LAN** or an optional **Zero-Trust End-to-End Encrypted (E2EE) Relay**—featuring a responsive Liquid Glass interface, low-latency remote desktop (`noVNC`), persistent multi-tab web terminals (`xterm.js`), live system telemetry, and host-enforced security. ✨

---

## ✨ What's New in v1.0.4

- 🎨 **Custom Wallpaper Rendering & iPad Photo Upload:** Fixed WebKit/Safari CSS custom-property URL resolution so uploaded wallpapers and `"Yours"` swatches render immediately, with automatic client-side JPEG transcoding/resizing for large or HEIC iPadOS Photo Library images.
- 🔢 **Smart Terminal Tab Numbering:** New terminal tabs now reuse the lowest available tab number (`bash 1`, `bash 2`, `bash 3`, ...) instead of incrementing monotonically forever when tabs are closed.
- 💻 **Persistent Multi-Tab Terminals:** Each terminal tab now keeps its own dedicated `xterm.js` stage container and WebSocket session across tab switches and view changes—no blank screens or refreshes required.
- 🔇 **Instant Mute & Silky-Smooth UI Updates:** Quick Action `Mute` invalidates the audio state cache immediately and updates UI controls in place, while live telemetry uses parallel polling and incremental DOM patching instead of full-page re-renders.

---

## 👀 Interactive Preview

Explore the responsive Liquid Glass workspace directly in your browser without installing anything:

- 🌐 **Interactive Multi-Device Preview:** Open **[`preview/RemotelyDEX-Preview.html`](preview/RemotelyDEX-Preview.html)** to inspect Desktop, iPad Landscape/Portrait, and iPhone layouts interactively.

<p align="center">
  <img src="docs/preview-overview.svg" alt="RemotelyDEX v1.0.4 Workspace, Multi-Tab Terminal & Zero-Trust Controls Preview" width="960" />
</p>

---

## 🌟 Key Features

- 🖥️ **Cross-Platform Remote Desktop (`noVNC` + `x11vnc` / Native RFB 3.8)**
  - Adaptive quality profiles (`Low`, `Balanced`, `High`), multi-monitor switching, and configurable cursor modes (`most`, `arrow`, `none`).
  - **Host-Enforced `RfbClientFilter`:** Drops unauthorized keyboard, pointer, clipboard, and resize events when `View-Only` or `Desktop Lock` is active.
  - **Connection Approval Gate:** Optionally require explicit host-owner approval before a remote desktop session begins.
  - **Touch & Tablet Ready:** Pinch-to-zoom, trackpad mode, collapsible shortcut key bar, and Wake Lock support.
- 💻 **Persistent Multi-Tab Web Terminal (`xterm.js`)**
  - Interactive PTY/ConPTY shell sessions over authenticated WebSockets with live resizing, lowest-available tab numbering (`bash 1`, `bash 2`, ...), and instant termination on session revocation or emergency lockdown.
- 🔒 **Zero-Trust End-to-End Encrypted Relay (Optional)**
  - Off by default; keeps private Tailscale/LAN workflows untouched.
  - Host identity pinned via **Ed25519** (`#fp=`) and **ECDSA P-256** (`#ecfp=`), with ephemeral **ECDH P-256** key exchange, **HKDF-SHA256**, **AES-256-GCM**, anti-replay sequence counters, and local **6-digit SAS** verification.
  - The relay server (`src/relay/relay_server.py`) never sees plaintext credentials, keystrokes, or screen pixels.
- 🛡️ **Defense-in-Depth Security**
  - One-time `setup-secret` (`0600`) deleted automatically after owner account creation.
  - `scrypt` password hashing, SQLite-persisted rate limiting, strict `Origin` + CSRF header checks, and dynamic CSP headers.
  - **TOTP MFA** (encrypted at rest), single-use recovery codes, and **Passkeys (WebAuthn)**.
  - **Security Checkup**, **Emergency Lockdown**, login/failed-attempt alerts (`ntfy` / webhook), and WAL-safe SQLite backups.
- 📊 **Live Telemetry, Shortcuts & Power Controls**
  - Real-time CPU, per-core load, memory, network throughput, disk usage, process list, service status, diagnostics, benchmark runner, app shortcuts, and password + token-confirmed power actions (`Lock`, `Mute/Unmute`, `Sleep`, `Restart`, `Shut down`).

---

## 🖥️ Cross-Platform Support

| Platform | Desktop Capture & Input | Terminal Backend | Installer & Upgrader |
|---|---|---|---|
| **Linux** 🐧 | Active X11 session + `x11vnc` | POSIX PTY (`bash`) | `install.sh` · `dist/install-remotelydex.sh` · `dist/remotelydex-upgrade.sh` |
| **Windows** 🪟 | Native RFB 3.8 (GDI capture + `SendInput`) | ConPTY / PowerShell | `dist/install-remotelydex.ps1` · `dist/remotelydex-upgrade.ps1` |
| **macOS** 🍎 | Native RFB 3.8 (CoreGraphics + `CGEvent`) | POSIX PTY (`zsh` / `bash`) | `dist/install-remotelydex-macos.sh` · `dist/remotelydex-macos-upgrade.sh` |

---

## ⚡ Quick Install & Upgrade

### 🐧 Linux (One-Line Bootstrap)
```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
```
*(Or from a local release archive: `bash install.sh` or `bash dist/install-remotelydex.sh`)*

### 🪟 Windows (PowerShell)
```powershell
powershell -ExecutionPolicy Bypass -File dist\install-remotelydex.ps1
```
*(Upgrade: `powershell -ExecutionPolicy Bypass -File dist\remotelydex-upgrade.ps1`)*

### 🍎 macOS (Terminal)
```bash
bash dist/install-remotelydex-macos.sh
```
*(Upgrade: `bash dist/remotelydex-macos-upgrade.sh`)*

On first launch, the installer sets up an isolated Python virtual environment, starts the service on `http://127.0.0.1:8770`, initializes SQLite WAL storage, and displays your **one-time setup code**! 🔐

### 🔄 Safe In-Place Upgrade (Automatic Rollback)
```bash
bash dist/remotelydex-upgrade.sh
```
Every upgrade verifies SHA-256 checksums, backs up your application and SQLite database cleanly, preserves all accounts, keys, and preferences, and rolls back automatically if the post-upgrade health check fails. 🛡️

---

## 🏗️ Architecture Overview

```text
  Browser / iPadOS / Mobile PWA (noVNC + xterm.js + WebCrypto)
        │
        ├── Private LAN / Tailscale ──────────────┐
        │                                         ▼
        └── Optional E2EE Relay ──▶ FastAPI Host Server (:8770)
            (Ed25519 + AES-GCM)       ├── Auth, MFA, WebAuthn & SQLite WAL
                                      ├── Pty/ConPTY WebSocket Manager
                                      ├── RfbClientFilter ──▶ x11vnc / NativeRFB (:5900)
                                      └── System Telemetry & Power/Audio Controls
```

📚 **Further Documentation:**
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — System design, data flows, and component boundaries
- [`docs/INSTALL.md`](docs/INSTALL.md) — Detailed installation, service setup, upgrade, and rollback guide
- [`docs/SECURITY-THREAT-MODEL.md`](docs/SECURITY-THREAT-MODEL.md) — Cryptographic guarantees, RFB filtering, and trust boundaries
- [`docs/FEATURE-COMPLETION.md`](docs/FEATURE-COMPLETION.md) — Full feature matrix
- [`docs/PERFORMANCE-REPORT.md`](docs/PERFORMANCE-REPORT.md) — Runtime profiles and performance characteristics
- [`docs/KNOWN-LIMITATIONS.md`](docs/KNOWN-LIMITATIONS.md) — Platform requirements and operational notes

---

## 📂 Repository Layout

```text
.
├── install.sh                       # One-line bootstrap installer (--upgrade supported)
├── LICENSE                          # MIT License
├── README.md                        # Project overview & quick start
├── requirements.txt                 # Pinned Python dependencies
├── dist/                            # Self-extracting installers & upgraders (Linux/Win/macOS)
├── preview/
│   └── RemotelyDEX-Preview.html     # Interactive offline multi-device UI preview
├── docs/                            # Architecture, install, security & release documentation
├── src/
│   ├── server/                      # FastAPI backend, OS adapters, Native RFB, E2EE, terminal
│   ├── relay/                       # Standalone zero-trust WebSocket relay server
│   └── web/                         # PWA frontend (HTML/CSS/JS, brand SVGs, noVNC, xterm.js)
├── tests/                           # 11 automated test suites (295 checks)
└── tools/                           # Installer/upgrader builders, icon renderer, owner recovery
```

---

## 🧪 Running the Test Suite

```bash
export RDX_OFFLINE_TEST=1
for t in tests/test_*.py; do
  python3 "$t"
done
```

All **11 test suites (295/295 checks)** cover authentication, MFA/WebAuthn, E2EE relay integration, RFB filtering, cross-platform adapters, installer/upgrade/rollback safety, branding, and v1.0.4 UI/API regressions.

---

## 📄 License

Released under the **[MIT License](LICENSE)**.
