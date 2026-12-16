<p align="center">
  <img src="src/web/assets/brand/brand-readme.svg" width="112" height="112" alt="RemotelyDEX Logo" />
</p>

<h1 align="center">RemotelyDEX v1.0.4 🚀</h1>

<p align="center">
  <strong>Control your computer from any browser — desktop, tablet, or phone.</strong><br/>
  Remote desktop, multi-tab terminal, live system monitor, and quick controls in one clean, self-hosted web app.
</p>

<p align="center">
  <a href="https://github.com/vaidantkukreja0934/RemotelyDEX/releases/latest"><img src="https://img.shields.io/github/v/release/vaidantkukreja0934/RemotelyDEX?display_name=tag&label=Latest%20release" alt="Latest release" /></a>
  <a href="https://github.com/vaidantkukreja0934/RemotelyDEX/actions/workflows/ci.yml"><img src="https://github.com/vaidantkukreja0934/RemotelyDEX/actions/workflows/ci.yml/badge.svg?branch=main" alt="Cross-platform CI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Works%20On-Linux%20%C2%B7%20Windows%20%C2%B7%20macOS-0ea5e9.svg" alt="Linux, Windows, macOS" />
  <img src="https://img.shields.io/badge/Encrypted-End--to--End-2ea44f.svg" alt="End-to-End Encrypted" />
  <img src="https://img.shields.io/badge/Web%20App-Desktop%20%C2%B7%20Tablet%20%C2%B7%20Mobile-7c3aed.svg" alt="Browser & PWA Ready" />
</p>

---

> **Stable release:** v1.0.4 is the latest published stable version. The `main` branch may contain newer unreleased work; use the Releases page for stable downloads.

**RemotelyDEX** turns your computer into a private, browser-based control center. Whether you're on your **laptop, tablet, or phone (Android, iOS, or desktop browser)**, you can view your screen, open terminal tabs, check system health, mute audio, or lock/restart your PC — without installing bloated client apps. ✨

Use it privately on your **home Wi-Fi / Tailscale**, or turn on optional **encrypted remote access** to reach your computer from anywhere in the world.

---

## 👀 Live Interactive Preview

Want to try the interface before installing?

- 🌐 **[Open Live Interactive Preview](https://vaidantkukreja0934.github.io/RemotelyDEX/)** — Explore the desktop, tablet, and mobile layouts and try the interface in your browser.
- The preview is a UI demonstration only. It does not connect to a computer, execute commands, or create an account.
- 💻 *(Offline / local copy: open [`preview/index.html`](preview/index.html) or [`preview/RemotelyDEX-Preview.html`](preview/RemotelyDEX-Preview.html) directly in any browser.)*

---

## ✨ What's New in v1.0.4

- 🎨 **Custom Wallpaper Fix:** Uploaded wallpapers and preview thumbnails now load reliably across all mobile and desktop browsers, with automatic optimization for large phone/tablet photos.
- 🔢 **Clean Terminal Tab Numbers:** Closing tabs and opening new ones now reuses the lowest free number (`bash 1`, `bash 2`, `bash 3`...) instead of counting up forever.
- 💻 **Smooth Multi-Tab Terminals:** Switching between terminal tabs or opening new ones keeps every existing terminal alive and responsive—no blank screens or page refreshes needed.
- ⚡ **Instant Mute & Faster UI:** Clicking `Mute` updates the button immediately, and live CPU/memory/network stats update smoothly in place without lag.

---

## 🌟 What You Can Do With RemotelyDEX

- 🖥️ **See & Control Your Screen**
  - Stream your desktop directly in the browser with smooth mouse, keyboard, and touch support (including trackpad mode, pinch-to-zoom, and quick shortcut keys).
  - Switch monitors, pick your quality (`Low`, `Balanced`, `High`), or enable **View-Only** and **Connection Approval** so nobody can touch your screen without your permission.
- 💻 **Multi-Tab Web Terminal**
  - Open multiple command-line tabs right from your browser (`bash` on Linux/macOS, PowerShell on Windows) with live resizing and instant cleanup when you sign out.
- 📊 **Live Computer Health & Quick Controls**
  - Watch real-time CPU, memory, storage, network speed, and running apps at a glance.
  - One-tap **Lock**, **Mute / Unmute**, **Sleep**, **Restart**, and **Shut Down** (protected by password + 2FA confirmation).
- 🔐 **Built-In Privacy & Security**
  - Protected by your own account, two-factor authentication (**2FA**), **Passkeys**, login history, and a one-click **Emergency Lockdown**.
  - Optional **End-to-End Encrypted Relay** (off by default) lets you connect from outside your home network without opening router ports—and the relay server can never read your password, keystrokes, or screen.
- 🎨 **Make It Yours**
  - Light, Dark, and Auto themes, custom accent colors, glass blur controls, and custom wallpaper uploads.
  - Installable as a **Web App (PWA)** on **Android, iOS, Windows, macOS, and Linux** so it opens full-screen just like a native app.

---

## ⚡ Easy Install

RemotelyDEX runs on one **host computer**. Your phone, tablet, or another computer connects to it in a browser — no server installation is needed on those devices.

**Before you start:** Install Python 3.10 or newer on the host. **Linux:** use the published stable release, **v1.0.4**. **Windows and macOS:** the v1.0.4 tag contains outdated v1.0.3 installer scripts, so use the corrected v1.0.4 installer scripts from `main` with the commands below. The `main` branch can contain other unreleased changes.

### 🐧 Linux (Ubuntu, Linux Mint, Debian)

```bash
git clone --branch v1.0.4 --depth 1 https://github.com/vaidantkukreja0934/RemotelyDEX.git
cd RemotelyDEX
bash dist/install-remotelydex.sh
```

### 🪟 Windows (PowerShell)

Install Python 3.10+ first (for example: `winget install Python.Python.3.12`). Then run:

```powershell
git clone --branch main --depth 1 https://github.com/vaidantkukreja0934/RemotelyDEX.git
cd RemotelyDEX
powershell -ExecutionPolicy Bypass -File .\dist\install-remotelydex.ps1
```

The installer configures RemotelyDEX as a per-user Scheduled Task.

### 🍎 macOS (Terminal)

Install Python 3.10+ first (for example: `brew install python@3.12`). Then run:

```bash
git clone --branch main --depth 1 https://github.com/vaidantkukreja0934/RemotelyDEX.git
cd RemotelyDEX
bash dist/install-remotelydex-macos.sh
```

The installer configures a per-user LaunchAgent. Allow Screen Recording and Accessibility permissions when macOS requests them for desktop capture and input.

### 🚀 What Happens Next?

1. The installer sets up RemotelyDEX and starts the host service.
2. It prints a **one-time setup code** when an owner account has not been created yet.
3. Open **http://127.0.0.1:8770** on the host, enter that code, and create your account.
4. From another device, open the host computer using its reachable LAN or private VPN address.

That is it — you are ready to connect! 🎉 Keep the setup code private; it is only for initial owner creation.

> **Linux desktop note:** Remote desktop capture currently requires an active X11 session and `x11vnc`. A Wayland-only session is not currently supported. See [Known Limitations](docs/KNOWN-LIMITATIONS.md).

### 🔄 Updating Later (Keeps Your Account & Settings)

Download or clone the version you want to install, then run the matching upgrader from inside that project folder. **Back up your data directory first.** The upgraders preserve your data and create an application backup.

**Linux**
```bash
bash dist/remotelydex-upgrade.sh
```

**Windows (PowerShell)**
```powershell
powershell -ExecutionPolicy Bypass -File .\dist\remotelydex-upgrade.ps1
```

**macOS**
```bash
bash dist/remotelydex-macos-upgrade.sh
```

For rollback and recovery instructions, see the [Installation & Recovery Guide](docs/INSTALL.md). Never delete the data directory during an upgrade — it contains your account, settings, and keys.

---

## 📚 Documentation

Want to dive deeper into how RemotelyDEX works under the hood?
- [`docs/INSTALL.md`](docs/INSTALL.md) — Full installation, service management, and upgrade guide
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — How the server, desktop stream, terminal, and E2EE relay fit together
- [`docs/SECURITY-THREAT-MODEL.md`](docs/SECURITY-THREAT-MODEL.md) — Encryption, authentication, and security design
- [`docs/FEATURE-COMPLETION.md`](docs/FEATURE-COMPLETION.md) — Complete feature list
- [`docs/PERFORMANCE-REPORT.md`](docs/PERFORMANCE-REPORT.md) — Speed, memory, and bandwidth profiles
- [`docs/KNOWN-LIMITATIONS.md`](docs/KNOWN-LIMITATIONS.md) — OS requirements and helpful notes
- [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) — Common setup, connection, desktop, and upgrade problems
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — How to contribute
- [`SECURITY.md`](SECURITY.md) — How to report security issues
- [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) — Community expectations

---

## 🧪 Running Tests

```bash
export RDX_OFFLINE_TEST=1
for t in tests/test_*.py; do
  python3 "$t"
done
```

---

## 🤝 Help, Bugs & Contributions

- 🐛 **Bug reports / feature ideas:** [Open an issue](https://github.com/vaidantkukreja0934/RemotelyDEX/issues/new/choose)
- 🔐 **Security reports:** Please read [SECURITY.md](SECURITY.md) before reporting a vulnerability.
- 🛠️ **Contributing:** See [CONTRIBUTING.md](CONTRIBUTING.md).
- ❤️ **Community:** Please follow our [Code of Conduct](CODE_OF_CONDUCT.md).

---

## 📄 License

MIT License — free to use, modify, and self-host. See [`LICENSE`](LICENSE).
