<p align="center">
  <img src="src/web/assets/brand/brand-dark.svg" width="84" height="84" alt="RemotelyDEX Logo" />
</p>

<h1 align="center">RemotelyDEX v1.0.4 🚀</h1>

<p align="center">
  <strong>Control your computer from any browser — desktop, tablet, or phone.</strong><br/>
  Remote desktop, multi-tab terminal, live system monitor, and quick controls in one clean, self-hosted web app.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Version-v1.0.4-4d8dff.svg" alt="Version v1.0.4" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Works%20On-Linux%20%C2%B7%20Windows%20%C2%B7%20macOS-0ea5e9.svg" alt="Linux, Windows, macOS" />
  <img src="https://img.shields.io/badge/Encrypted-End--to--End-2ea44f.svg" alt="End-to-End Encrypted" />
  <img src="https://img.shields.io/badge/Web%20App-Desktop%20%C2%B7%20Tablet%20%C2%B7%20Mobile-7c3aed.svg" alt="Browser & PWA Ready" />
</p>

---

**RemotelyDEX** turns your computer into a private, browser-based control center. Whether you're on your **laptop, tablet, or phone (Android, iOS, or desktop browser)**, you can view your screen, open terminal tabs, check system health, mute audio, or lock/restart your PC — without installing bloated client apps. ✨

Use it privately on your **home Wi-Fi / Tailscale**, or turn on optional **encrypted remote access** to reach your computer from anywhere in the world.

---

## 👀 Live Interactive Preview

Want to try the interface before installing?

- 🌐 **[Open Live Interactive Preview](https://vaidantkukreja0934.github.io/RemotelyDEX/)** — Click through the Desktop, Tablet, and Mobile layouts, switch themes, and test the UI right in your browser.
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

Pick your operating system and run **one command**:

### 🐧 Linux (Ubuntu, Mint, Debian & more)
```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
```

### 🪟 Windows (PowerShell)
```powershell
powershell -ExecutionPolicy Bypass -File dist\install-remotelydex.ps1
```

### 🍎 macOS (Terminal)
```bash
bash dist/install-remotelydex-macos.sh
```

### 🚀 What Happens Next?
1. The installer automatically sets up RemotelyDEX and starts it in the background.
2. When it finishes, it prints a **one-time setup code**.
3. Open **`http://127.0.0.1:8770`** in your browser, paste the setup code, and create your username and password.
4. You're in! 🎉

### 🔄 Updating Later (Keeps All Your Settings & Account)
Run the upgrade script anytime to update safely with automatic backup and rollback:
- **Linux:** `curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash -s -- --upgrade`
- **Windows:** `powershell -ExecutionPolicy Bypass -File dist\remotelydex-upgrade.ps1`
- **macOS:** `bash dist/remotelydex-macos-upgrade.sh`

---

## 📚 Documentation

Want to dive deeper into how RemotelyDEX works under the hood?
- [`docs/INSTALL.md`](docs/INSTALL.md) — Full installation, service management, and upgrade guide
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — How the server, desktop stream, terminal, and E2EE relay fit together
- [`docs/SECURITY-THREAT-MODEL.md`](docs/SECURITY-THREAT-MODEL.md) — Encryption, authentication, and security design
- [`docs/FEATURE-COMPLETION.md`](docs/FEATURE-COMPLETION.md) — Complete feature list
- [`docs/PERFORMANCE-REPORT.md`](docs/PERFORMANCE-REPORT.md) — Speed, memory, and bandwidth profiles
- [`docs/KNOWN-LIMITATIONS.md`](docs/KNOWN-LIMITATIONS.md) — OS requirements and helpful notes

---

## 🧪 Running Tests

```bash
export RDX_OFFLINE_TEST=1
for t in tests/test_*.py; do
  python3 "$t"
done
```

---

## 📄 License

MIT License — free to use, modify, and self-host. See [`LICENSE`](LICENSE).
