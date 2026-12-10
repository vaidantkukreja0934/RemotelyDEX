<!-- RemotelyDEX README -->

<p align="center">
  <img src="src/web/assets/brand/brand-dark.svg" width="84" height="84" alt="RemotelyDEX logo" />
</p>

<h1 align="center">RemotelyDEX v1.0.1 🚀</h1>

<p align="center">
  <strong>A fast, self-hosted remote desktop, terminal and system control centre for Linux — accessible through your web browser.</strong>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/E2EE-Ed25519%20%2B%20AES--256--GCM-2ea44f.svg" alt="End-to-end encryption" />
  <img src="https://img.shields.io/badge/Access-Web%20Browser-7c3aed.svg" alt="Browser access" />
</p>

---

**RemotelyDEX** lets you remotely access and manage your Linux computer through a web browser. Connect over your private LAN or Tailscale, or optionally use the Zero-Trust End-to-End Encrypted (E2EE) Relay for remote access.

It brings remote desktop streaming, an interactive web terminal, live system monitoring and system controls together in one interface. ✨

## 🔗 Links & Downloads

- 🌐 **Live Preview:** https://vaidantkukreja0934.github.io/RemotelyDEX/
- 📦 **Latest Release:** https://github.com/vaidantkukreja0934/RemotelyDEX/releases/latest
- ⬇️ **Download v1.0.1 ZIP:** https://github.com/vaidantkukreja0934/RemotelyDEX/releases/download/v1.0.1/RemotelyDEX-v1.0.1-final.zip
- 📚 **Installation Guide:** [docs/INSTALL.md](docs/INSTALL.md)
- 💻 **Source Code:** https://github.com/vaidantkukreja0934/RemotelyDEX
- 🐛 **Issues & Bug Reports:** https://github.com/vaidantkukreja0934/RemotelyDEX/issues

### 🔐 Verify your download (SHA-256)

```text
fdeeb605254e008ad2054784fdfb0468354294b85a962d4b6c7f62e4109f5b38  RemotelyDEX-v1.0.1-final.zip
```

Run `sha256sum RemotelyDEX-v1.0.1-final.zip` and compare the result with the checksum above. The same checksum is published in the release's `SHA256SUMS` file.

## 👀 Live Preview

Explore the RemotelyDEX interface before installing:

### 👉 [Open the RemotelyDEX Live Preview](https://vaidantkukreja0934.github.io/RemotelyDEX/)

The preview runs directly in your browser and demonstrates the interface and layout. It is a demonstration only: preview controls are simulated and are not connected to a real computer.

After installing RemotelyDEX on the Linux computer you want to manage, open its web interface in a browser from another device. No separate native client application is required. 🌐

---

## ✨ Features

### 🖥️ Remote Desktop
- Remote Linux desktop streaming using `x11vnc` and noVNC.
- Adaptive quality profiles: Low, Balanced and High.
- Multi-monitor switching and configurable cursor modes.
- View-only mode and Desktop Lock with host-enforced input filtering.
- Optional host-owner approval before a remote desktop session begins.
- Browser-based desktop controls with touch-friendly interaction support.

### 💻 Interactive Web Terminal
- Real PTY shell sessions powered by `xterm.js`.
- Authenticated WebSocket connections.
- Resizable terminal sessions.
- Sessions terminate when access is revoked or Emergency Lockdown is activated.

### 🔒 Optional Zero-Trust E2EE Relay
- Disabled by default.
- Designed for remote connectivity without exposing plaintext credentials, keystrokes or screen pixels to the relay server.
- Ed25519 host identity pinning and ECDSA P-256 identity binding.
- Ephemeral ECDH key exchange, HKDF-SHA256 and AES-256-GCM encryption.
- Local six-digit Short Authentication String (SAS) verification.
- Anti-replay sequence numbers and protection against untrusted first-time pairing or identity changes.

### 🛡️ Authentication & Security
- One-time first-run setup secret.
- Scrypt password hashing.
- Persistent SQLite-backed rate limiting.
- CSRF protection, strict Origin validation and dynamic Content Security Policy.
- TOTP multi-factor authentication and recovery codes.
- Passkeys / WebAuthn support.
- Security Checkup and Emergency Lockdown.
- New-device and failed-login notifications through ntfy or webhooks.
- Database backup and download with SQLite WAL-safe handling.

### 📊 System Monitoring & Controls
- Live CPU, memory, network and disk information.
- System service status and diagnostics.
- Performance benchmark runner.
- Application shortcuts.
- Password- and token-confirmed power actions.

---

## ⚡ Quick Installation

### Option A — Install directly from GitHub

```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | RDX_REPO="vaidantkukreja0934/RemotelyDEX" bash
```

### Option B — Install from the repository

```bash
git clone https://github.com/vaidantkukreja0934/RemotelyDEX.git
cd RemotelyDEX
bash install.sh
```

You can also run the standalone installer:

```bash
bash dist/install-remotelydex.sh
```

### 🔑 First-time setup

The installer creates an isolated Python virtual environment, configures the `remotelydex` systemd user service, initializes the SQLite database and displays a one-time setup code.

The local service uses:

```text
http://127.0.0.1:8770
```

Follow the [installation guide](docs/INSTALL.md) to complete setup and configure remote access.

## 🔄 Safe In-Place Upgrade

For an existing installation, use:

```bash
bash dist/remotelydex-upgrade.sh
```

The upgrader is designed to:
- Verify application files using SHA-256 hashes.
- Back up the existing application and SQLite database.
- Preserve existing accounts, keys and settings.
- Handle SQLite WAL data safely.
- Roll back automatically if the post-upgrade health check fails.

Always keep a verified backup before performing an upgrade.

---

## 📋 Requirements

### 🐧 Linux host
- A supported Linux distribution such as Ubuntu, Linux Mint or Debian.
- Python 3.10 or newer.
- `python3-venv`.
- systemd user-service support.

### 🌐 Browser access
- A modern web browser with JavaScript and WebSocket support.
- A network connection to the RemotelyDEX host.

RemotelyDEX runs on the Linux computer you want to control. You access its web interface through a browser on another device.

### 🖥️ Remote desktop
- An active X11 desktop session.
- `x11vnc` for desktop capture.
- Pure Wayland desktop capture is not currently supported.

### 🔐 Secure connections
- Use Tailscale or a private LAN for private access.
- For HTTPS, use Tailscale or a TLS reverse proxy such as Caddy or Nginx.
- Passkeys / WebAuthn require HTTPS or localhost and the appropriate relying-party configuration.

---

## 📂 Repository Layout

```text
.
├── install.sh
├── LICENSE
├── README.md
├── requirements.txt
├── dist/
│   ├── install-remotelydex.sh
│   └── remotelydex-upgrade.sh
├── preview/
│   └── RemotelyDEX-Preview.html
├── docs/
│   ├── ARCHITECTURE.md
│   ├── FEATURE-COMPLETION.md
│   ├── INSTALL.md
│   ├── KNOWN-LIMITATIONS.md
│   ├── PERFORMANCE-REPORT.md
│   ├── SECURITY-THREAT-MODEL.md
│   └── sudoers-power.example
├── src/
│   ├── server/
│   ├── relay/
│   └── web/
├── tests/
└── tools/
```

---

## 🧪 Running the Automated Tests

```bash
export RDX_OFFLINE_TEST=1

for t in tests/test_*.py; do
  python3 "$t"
done
```

---

## 📄 License

RemotelyDEX is released under the **[MIT License](LICENSE)**.
