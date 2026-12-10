<!-- RemotelyDEX README -->
<p align="center">
  <img src="src/web/assets/brand/brand-dark.svg" width="84" height="84" alt="RemotelyDEX logo">
</p>

<h1 align="center">RemotelyDEX</h1>

<p align="center">
  <strong>💻 Your computer. Your browser. Your control.</strong>
</p>

<p align="center">
  Access and manage your own computer from another device — wherever you are.
  <br>
  Open a browser on your phone, tablet, laptop, or desktop. That's it.
</p>

<p align="center">
  <a href="https://vaidantkukreja0934.github.io/RemotelyDEX/"><strong>✨ Try the interactive preview</strong></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/vaidantkukreja0934/RemotelyDEX/releases/latest"><strong>⬇️ Get RemotelyDEX</strong></a>
  &nbsp;·&nbsp;
  <a href="docs/PRODUCT-GUIDE.md">📖 Explore the guide</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Version-1.0.2-2563eb" alt="Version 1.0.2">
  <img src="https://img.shields.io/badge/Works%20on-Linux%20%7C%20Windows%20%7C%20macOS-0f766e" alt="Linux Windows macOS">
  <img src="https://img.shields.io/badge/Access-Any%20modern%20browser-7c3aed" alt="Browser access">
  <img src="https://img.shields.io/badge/License-MIT-64748b" alt="MIT License">
</p>

---

## 👋 Meet RemotelyDEX

Imagine leaving your computer at home and being able to check on it, use its desktop, open a terminal, or see how it's doing — from another device.

**That's what RemotelyDEX is for.**

Install RemotelyDEX on the computer you want to access. Then open its web page from another device and sign in. Your browser becomes the control panel for your computer.

No separate RemotelyDEX app is needed on the device you're using to connect.

## 🌍 Use the device you already have

RemotelyDEX has two simple sides:

| 🖥️ The computer you want to manage | 📱 The device you connect from |
|---|---|
| Install RemotelyDEX here. This is the **host**. | Open RemotelyDEX in a modern web browser. |
| Supported: **Linux, Windows, macOS**. | Phones, tablets, laptops, desktops — all welcome. |
| This computer does the work. | This is your window into that computer. |

**For example:** install it on a Linux PC at home, then connect from a Windows laptop, an Android phone, an iPad, or another computer. The connecting device does not need to run the same operating system.

## ✨ What can you do?

<details open>
<summary><strong>🖱️ See and use your computer</strong></summary>

- View and control the remote computer's desktop from your browser.
- Use touch-friendly controls on supported mobile and tablet browsers.
- Switch to view-only access when you only want to watch.
- Require approval on the host before a desktop session begins.

</details>

<details open>
<summary><strong>⌨️ Open a remote terminal</strong></summary>

- Use a terminal on the remote computer without sitting in front of it.
- Run commands in the host's normal shell.
- End active sessions when access is no longer allowed.

</details>

<details open>
<summary><strong>📊 Keep an eye on your computer</strong></summary>

- Check processor, memory, storage, and network activity.
- See useful system and service information.
- Run diagnostics and performance checks.
- Use configured shortcuts and supported power controls.

</details>

<details>
<summary><strong>🔐 Protect access to your computer</strong></summary>

- Create your owner account during first-time setup.
- Sign in with a password.
- Add extra protection with an authenticator code or passkey.
- Review active sessions, trusted devices, and sign-in history.
- Approve desktop access, use view-only mode, or enable emergency lockdown.

</details>

<details>
<summary><strong>🌐 Connect in the way that suits you</strong></summary>

- **At home:** connect over your trusted home network.
- **Away from home:** use a private VPN such as Tailscale.
- **Advanced setup:** use HTTPS through a properly configured reverse proxy.
- **Optional relay:** run your own relay when a direct connection isn't practical.

The relay is optional and is off by default. You do not need to set one up just to use RemotelyDEX on a private network.

</details>

## 🎮 Try it before installing

<p align="center">
  <a href="https://vaidantkukreja0934.github.io/RemotelyDEX/">
    <img src="https://img.shields.io/badge/OPEN%20THE%20INTERACTIVE%20PREVIEW-Launch%20demo-2563eb?style=for-the-badge" alt="Open the interactive preview">
  </a>
</p>

Explore the screens and try the interface in your browser.

**A quick note:** this is a demonstration of the design and interactions. It is not connected to a real computer, so it won't sign you into a host, show a live desktop, or run real commands.

## 🚀 Install RemotelyDEX — step by step

**Good news:** you only install RemotelyDEX on the computer you want to control. The phone, tablet, or other computer you connect from only needs a web browser.

### Before you start

- Choose the computer that will stay on and that you want to access.
- You need an internet connection while installing.
- RemotelyDEX needs **Python 3.10 or newer** on that computer. The steps below show how to get it if you don't have it.
- Downloading and installing RemotelyDEX does not require you to create an account first.

<details open>
<summary><strong>🐧 Linux (Linux Mint, Ubuntu and similar)</strong></summary>

**1. Open Terminal** on the computer you want to access.

**2. Make sure Python and the installer tools are ready.** On Linux Mint or Ubuntu, copy and paste:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl
```

**3. Install RemotelyDEX.** Copy and paste this:

```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
```

Wait for the installer to finish. It will tell you if anything is missing and, on a first installation, show a one-time setup code.

</details>

<details>
<summary><strong>🪟 Windows 10 / 11</strong></summary>

**1. Install Python (if you don't already have Python 3.10 or newer).**

Open PowerShell and run:

```powershell
winget install Python.Python.3.12
```

When it finishes, close PowerShell and open it again.

**2. Download and install RemotelyDEX.**

Copy this entire block into PowerShell and press Enter. It downloads the official release, unpacks it into your Downloads folder, and starts the installer:

```powershell
$zip = Join-Path $env:TEMP "RemotelyDEX-v1.0.2.zip"
$folder = Join-Path $env:USERPROFILE "Downloads\RemotelyDEX"
Invoke-WebRequest "https://github.com/vaidantkukreja0934/RemotelyDEX/releases/download/v1.0.2/RemotelyDEX-v1.0.2.zip" -OutFile $zip
Expand-Archive -LiteralPath $zip -DestinationPath $folder -Force
$installer = Get-ChildItem -Path $folder -Filter "install-remotelydex.ps1" -Recurse | Select-Object -First 1
if (-not $installer) { throw "Installer not found. Please re-download the release ZIP." }
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $installer.FullName
```

Keep the PowerShell window open until the installer says it has finished.

</details>

<details>
<summary><strong>🍎 macOS</strong></summary>

**1. Make sure Python 3.10 or newer is installed.**

If you use Homebrew, open Terminal and run:

```bash
brew install python@3.12
```

If you don't use Homebrew, install Python 3.10 or newer from [python.org](https://www.python.org/downloads/macos/).

**2. Install RemotelyDEX.**

Open Terminal and copy and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
```

The quick installer detects macOS and selects the macOS installer automatically.

</details>

### 🔑 Finish setting up your account

When installation finishes:

1. On the computer where you installed RemotelyDEX, open a browser.
2. Go to **http://127.0.0.1:8770**.
3. Enter the one-time setup code shown by the installer.
4. Create your username and password.
5. Sign in. You're ready! 🎉

**Keep your setup code private.** It is only for creating the first owner account. Don't post it or send it to anyone.

### 📱 Want to connect from another device?

First finish the setup above on the computer itself. The default installation listens only on that computer for safety. To connect from a phone, tablet, or another computer, you must also set up access through your trusted home network or a private VPN such as Tailscale.

Follow [How to connect from another device](docs/INSTALL.md#4-connect-from-your-phone-tablet-or-another-computer) before opening access beyond the computer itself. **Do not expose plain HTTP directly to the public internet.**

Need help with updates, backups, or recovery? See the [complete installation guide](docs/INSTALL.md).

## 🧭 How do I connect?

Choose the method that matches where you are:

- 🏠 **Same network:** open the computer's address from another device on your trusted home or office network.
- 🔒 **Private access from elsewhere:** connect through a private VPN such as Tailscale.
- 🌐 **Custom remote setup:** use HTTPS with a correctly configured reverse proxy.
- 🔁 **Optional relay:** set up a relay you control if direct access isn't suitable.

**Stay safe:** don't expose the host to the public internet over plain, unencrypted HTTP. Use a trusted private network, VPN, or correctly configured HTTPS. Read the [security guide](docs/SECURITY-THREAT-MODEL.md) before enabling public access.

## 🧩 What computers are supported?

| Computer running RemotelyDEX | Notes |
|---|---|
| 🐧 Linux | Desktop control currently needs an active X11 session. The current desktop capture path does not support pure Wayland sessions. |
| 🪟 Windows | Uses Windows desktop support. Secure desktop and UAC screens are not part of normal desktop viewing. |
| 🍎 macOS | You must allow the required Screen Recording and Accessibility permissions for desktop control. |

The host needs Python 3.10 or newer. The device you connect from only needs a modern browser and a network path to the host.

## ✅ How well has it been tested?

The v1.0.2 automated GitHub test runs completed successfully:

| Test computer used by GitHub | Automated checks | Result |
|---|---:|---|
| Linux (Ubuntu) | 215 | ✅ Passed |
| Windows | 191 | ✅ Passed |
| macOS | 191 | ✅ Passed |

These automated checks cover the shared application, sign-in and security features, connection and relay behavior, platform-specific code, and installation/update paths. Some checks only apply to a particular operating system, so they are marked as skipped where they do not apply.

**Honest status:** passing automated tests does not mean every feature has been physically tested on every kind of computer. Full hands-on validation of native desktop capture and input on Windows and macOS is still outstanding.

See the [testing report](docs/TESTING-AND-VALIDATION.md) for what was tested and what still needs real-device testing.

## 🔄 Updating RemotelyDEX

Already installed it? Use the upgrade script for your computer's operating system. The upgrade process is designed to keep your existing account and settings.

- Linux: `bash dist/remotelydex-upgrade.sh`
- Windows: `powershell -ExecutionPolicy Bypass -File .\dist\remotelydex-upgrade.ps1`
- macOS: `bash dist/remotelydex-macos-upgrade.sh`

**Important:** don't delete the RemotelyDEX data folder when updating. It contains your account and application information. Make a backup before an upgrade. Full instructions are in the [upgrade guide](docs/INSTALL.md).

## 📚 Want to learn more?

| Guide | What's inside |
|---|---|
| [📖 Product guide](docs/PRODUCT-GUIDE.md) | A plain-language tour of RemotelyDEX and how to use it. |
| [🧱 How it works](docs/ARCHITECTURE.md) | A deeper look at how the pieces fit together. |
| [🛠️ Installation and upgrades](docs/INSTALL.md) | Setup, updates, backups, and recovery. |
| [✅ Feature list](docs/FEATURE-COMPLETION.md) | Features and their implementation status. |
| [🧪 Testing report](docs/TESTING-AND-VALIDATION.md) | Automated tests, platform coverage, and limitations. |
| [🔐 Security guide](docs/SECURITY-THREAT-MODEL.md) | How access is protected and what to consider before remote access. |
| [⚠️ Known limitations](docs/KNOWN-LIMITATIONS.md) | Current limitations and platform notes. |
| [🕰️ Project history](docs/DEVELOPMENT-HISTORY.md) | How the project has evolved. |
| [📝 Changelog](CHANGELOG.md) | What changed in each release. |

## 📦 Project status

**Latest release: v1.0.2** — available now.

RemotelyDEX is built for people who want to manage their own computers through a browser, with the host running on Linux, Windows, or macOS. The interactive preview is available online, and the automated cross-platform test results are published above.

## 💙 License

RemotelyDEX is open source under the [MIT License](LICENSE).
