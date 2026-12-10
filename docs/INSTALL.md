# 🚀 RemotelyDEX — Easy Installation Guide

Welcome! This guide walks you through installing RemotelyDEX without assuming you are a developer.

**In simple terms:** install RemotelyDEX on the computer you want to control. Then use a web browser on that computer to create your account. When you're ready, you can set up safe access from your other devices.

You do **not** install RemotelyDEX on your phone, tablet, or the device you use to connect.

## 1. Choose the computer you want to access

RemotelyDEX can be installed on:

- 🐧 Linux (including Linux Mint and Ubuntu)
- 🪟 Windows 10 or 11
- 🍎 macOS

The computer needs **Python 3.10 or newer**. Don't worry if you don't know what Python is — the steps below show how to install it.

## 2. Install RemotelyDEX

Choose the instructions for the operating system on the computer you want to access. Follow the steps in order and copy the commands exactly.

### 🐧 Linux (Linux Mint, Ubuntu and similar)

**Step 1 — Open Terminal.**

On Linux Mint, press `Ctrl + Alt + T`.

**Step 2 — Prepare the computer.**

Copy and paste this command, then press Enter:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl
```

Your computer may ask for your Linux password. Type it and press Enter. The password may not appear while you type — that's normal.

**Step 3 — Install RemotelyDEX.**

Copy and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
```

Wait until the installer reports that installation is complete. If it says Python 3.10 or newer is required, your Linux version may have an older Python; install a supported Python version before trying again.

### 🪟 Windows 10 or Windows 11

**Step 1 — Open PowerShell.**

Open the Start menu, type **PowerShell**, and open it. You do not normally need to run it as Administrator.

**Step 2 — Install Python if needed.**

If Python 3.10 or newer is not already installed, paste:

```powershell
winget install Python.Python.3.12
```

When installation finishes, close PowerShell and open it again.

**Step 3 — Download and install RemotelyDEX.**

Copy this whole block into PowerShell and press Enter. It downloads the official v1.0.2 release ZIP, extracts it, finds the installer, and runs it:

```powershell
$zip = Join-Path $env:TEMP "RemotelyDEX-v1.0.2.zip"
$folder = Join-Path $env:USERPROFILE "Downloads\RemotelyDEX"
Invoke-WebRequest "https://github.com/vaidantkukreja0934/RemotelyDEX/releases/download/v1.0.2/RemotelyDEX-v1.0.2.zip" -OutFile $zip
Expand-Archive -LiteralPath $zip -DestinationPath $folder -Force
$installer = Get-ChildItem -Path $folder -Filter "install-remotelydex.ps1" -Recurse | Select-Object -First 1
if (-not $installer) { throw "Installer not found. Please download the release ZIP again." }
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $installer.FullName
```

Keep the PowerShell window open until the installer finishes. RemotelyDEX will be set to start when you sign in to Windows.

### 🍎 macOS

**Step 1 — Open Terminal.**

Open Finder → Applications → Utilities → Terminal.

**Step 2 — Install Python if needed.**

If you already have Homebrew, run:

```bash
brew install python@3.12
```

If you don't use Homebrew, download and install Python 3.10 or newer from [python.org](https://www.python.org/downloads/macos/).

**Step 3 — Install RemotelyDEX.**

Copy and paste this into Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
```

The quick installer recognises macOS and chooses the correct installer automatically.

## 3. Create your owner account

When the installer finishes, it displays a one-time setup code the first time you install RemotelyDEX.

1. On the same computer where you installed RemotelyDEX, open Chrome, Firefox, Safari, Edge, or another modern browser.
2. Enter this address: **http://127.0.0.1:8770**
3. Enter the one-time setup code shown by the installer.
4. Create your username and password.
5. Sign in.

🎉 You're in! Your RemotelyDEX account is ready.

**Important:** keep the one-time setup code private. It is only for the first owner-account setup. Do not share it in screenshots, messages, or public posts.

If the page does not open, first check that the installer finished successfully and that the RemotelyDEX service is running. The default address works on the computer where RemotelyDEX is installed.

## 4. Connect from your phone, tablet, or another computer

The default installation listens only on the host computer (`127.0.0.1`). This is intentional: it prevents other devices from reaching the service before you choose how to protect remote access.

To connect from another device, you must:

1. Choose a trusted connection method, preferably a private VPN such as Tailscale.
2. Configure RemotelyDEX to listen on a network interface reachable through that private connection.
3. Allow access to port **8770** only from the trusted network or VPN.
4. Open the host's reachable address in the browser on your other device.

**Do not simply open port 8770 to the whole internet. Do not use plain HTTP over an untrusted public network.** For public-facing access, use a correctly configured HTTPS reverse proxy or a properly secured relay that you operate yourself.

If you are not comfortable changing network or firewall settings, keep using RemotelyDEX on the same computer until you can follow a trusted VPN setup guide. Do not guess at router settings.

## 5. What happens after installation?

RemotelyDEX sets itself up to start automatically when you sign in:

- **Linux:** starts as a systemd user service.
- **Windows:** starts through a Windows sign-in task.
- **macOS:** starts as a background login service (LaunchAgent).

The application listens on port **8770** by default. The first installation creates a separate data folder for your account and settings.

## 6. Updating RemotelyDEX

When a newer version is released, download that version and use its **upgrade** instructions. Do not use the fresh-install steps as a replacement for an upgrade.

The upgrade process is designed to preserve your account and settings. Still, make a backup before updating.

- Linux: `bash dist/remotelydex-upgrade.sh`
- Windows: `powershell -ExecutionPolicy Bypass -File .\dist\remotelydex-upgrade.ps1`
- macOS: `bash dist/remotelydex-macos-upgrade.sh`

**Never delete the RemotelyDEX data folder when updating.** It contains your account and application information.

## 7. Where is my RemotelyDEX data?

These folders contain your account database and settings. Keep them safe.

| Computer | Data folder |
|---|---|
| Linux | `~/.local/share/remotelydex/data` |
| Windows | `%LOCALAPPDATA%\RemotelyDEX\data` |
| macOS | `~/Library/Application Support/RemotelyDEX/data` |

Back up this folder before major changes, upgrades, or recovery work.

## 8. If something goes wrong

- **The installer says Python is missing or too old:** install Python 3.10 or newer, close and reopen your terminal, then try again.
- **The installer says a package is missing on Linux:** run the Linux preparation command in Step 2, then retry.
- **The browser says it cannot reach the page:** check that installation completed and the RemotelyDEX service is running. On the host itself, try `http://127.0.0.1:8770`.
- **You lost the setup code before creating the owner account:** do not delete the data folder. Use the documented recovery procedure or ask for help.
- **You are upgrading an existing installation:** use the upgrader, not the fresh installer, and keep the data folder.

## 9. More advanced help

The following details are for administrators who want to manage the background service or diagnose the installation.

### Linux service

```bash
systemctl --user status remotelydex
systemctl --user restart remotelydex
journalctl --user -u remotelydex -f
```

### Windows service

Open **Task Scheduler** and look for the task named **RemotelyDEX**. It starts when your Windows account signs in.

### macOS service

```bash
launchctl print gui/$(id -u)/com.remotelydex.server
launchctl kickstart -k gui/$(id -u)/com.remotelydex.server
```

### Backups and recovery

For account recovery, use the guarded `tools/recover-owner.py` utility only after backing up the data folder/database. Do not manually edit password hashes or security tables.

Uninstalling the application and deleting its data are separate actions. Deleting the data folder permanently removes local accounts, settings, keys, and application state. Back it up first and only delete it if you intentionally want to erase all RemotelyDEX data.

---

Need more help? Open an issue in the [RemotelyDEX GitHub repository](https://github.com/vaidantkukreja0934/RemotelyDEX/issues).
