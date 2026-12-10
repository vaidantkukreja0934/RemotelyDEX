# RemotelyDEX v1.0.2 — Installation, Upgrade, Rollback & Recovery

RemotelyDEX is installed on the **remote host** (the computer you want to manage). The device you connect from does not need a RemotelyDEX installation: open the host URL in a compatible modern browser on a phone, tablet, laptop, or desktop.

## Supported host platforms

| Host OS | Fresh installer | In-place upgrader | Service runner | Default application data |
|---|---|---|---|---|
| Linux | `dist/install-remotelydex.sh` (also selected by `install.sh`) | `dist/remotelydex-upgrade.sh` | systemd user service | `~/.local/share/remotelydex/data` |
| Windows | `dist/install-remotelydex.ps1` | `dist/remotelydex-upgrade.ps1` | Windows user logon Scheduled Task | `%LOCALAPPDATA%\RemotelyDEX\data` |
| macOS | `dist/install-remotelydex-macos.sh` (also selected by `install.sh`) | `dist/remotelydex-macos-upgrade.sh` | LaunchAgent | `~/Library/Application Support/RemotelyDEX/data` |

All host platforms require **Python 3.10 or newer**. The browser client needs a current browser with JavaScript modules, WebSockets, and Web Crypto support. WebAuthn/passkeys require HTTPS or localhost and a correctly configured relying-party origin.

## Linux installation

For a fresh installation directly from the public repository:

```bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
```

Or, from the extracted release archive/repository root:

```bash
bash dist/install-remotelydex.sh
```

The installer performs Python/venv preflight checks, verifies its embedded application archive, stages and validates files, installs dependencies in an isolated virtual environment, preserves an existing data directory, and configures the `remotelydex` systemd user service when systemd is available.

Default paths:
- Application: `~/.local/share/remotelydex/app`
- Data and SQLite database: `~/.local/share/remotelydex/data`
- Upgrade backups: `~/.local/share/remotelydex/backups/`
- Service: `~/.config/systemd/user/remotelydex.service`
- Default listener: `127.0.0.1:8770`

## Windows installation

Open PowerShell in the extracted release/repository directory:

```powershell
powershell -ExecutionPolicy Bypass -File .\dist\install-remotelydex.ps1
```

The installer checks for Python 3.10+, creates an isolated virtual environment, installs the application, and can register/start a RemotelyDEX user logon Scheduled Task. The default listener port is `8770`.

Default paths:
- Application: `%LOCALAPPDATA%\RemotelyDEX\app`
- Data: `%LOCALAPPDATA%\RemotelyDEX\data`
- Upgrade backups: `%LOCALAPPDATA%\RemotelyDEX\backups\`

If Python is not installed, install Python 3.10 or newer (for example, `winget install Python.Python.3.12`) and rerun the installer. Remote desktop capture/input is limited to the interactive user desktop; secure desktop/UAC screens are not part of the ordinary user-session capture.

## macOS installation

Open Terminal in the extracted release/repository directory:

```bash
bash dist/install-remotelydex-macos.sh
```

The installer checks for Python 3.10+, creates an isolated virtual environment, installs the application, and registers the `com.remotelydex.server` LaunchAgent.

Default paths:
- Application: `~/Library/Application Support/RemotelyDEX/app`
- Data: `~/Library/Application Support/RemotelyDEX/data`
- Upgrade backups: `~/Library/Application Support/RemotelyDEX/backups/`
- LaunchAgent: `~/Library/LaunchAgents/com.remotelydex.server.plist`

If needed, install Python 3.10 or newer (for example, `brew install python@3.12`). For remote desktop capture and input, grant RemotelyDEX the required **Screen Recording** and **Accessibility** permissions in System Settings → Privacy & Security.

## First-run owner setup

1. Start the installed host service/task/agent.
2. Read the one-time setup code printed by the installer.
3. From another device, open the host's reachable URL in a compatible browser. The default local listener is `http://127.0.0.1:8770`; a remote device needs a trusted LAN/VPN route or a correctly configured HTTPS endpoint.
4. Enter the setup code and create the owner account.
5. Configure MFA/passkeys and review session, desktop-approval, and network-access settings.

The one-time setup code is for initial owner creation. Do not publish it, include it in screenshots, or reuse CI/test setup codes.

## Safe in-place upgrades

Use the upgrader for the host operating system. Do not run a fresh installer as a substitute for an upgrade when preserving an existing installation.

Linux:

```bash
bash dist/remotelydex-upgrade.sh
```

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\dist\remotelydex-upgrade.ps1
```

macOS:

```bash
bash dist/remotelydex-macos-upgrade.sh
```

The platform upgraders stage/verify the new application, create a backup, preserve the separate runtime data directory, and include rollback handling for failures in their supported upgrade paths. Keep a separate backup of important data before upgrading; no automated rollback can protect against disk failure or unrelated host damage.

**Never delete the data directory during an in-place upgrade.** It contains the account database and security/application state.

## Optional self-hosted relay

The relay is optional. Private LAN or VPN access does not require it. If you choose to operate a public relay, deploy it behind correctly configured TLS, configure the relay URL and allowed origins, and review [SECURITY-THREAT-MODEL.md](SECURITY-THREAT-MODEL.md) before enabling public access. Do not expose the host service over untrusted networks using plain HTTP.

## Service management

Linux user service:

```bash
systemctl --user status remotelydex
systemctl --user restart remotelydex
journalctl --user -u remotelydex -f
```

Windows: use Task Scheduler to inspect the RemotelyDEX logon task and its last-run status.

macOS LaunchAgent:

```bash
launchctl print gui/$(id -u)/com.remotelydex.server
launchctl kickstart -k gui/$(id -u)/com.remotelydex.server
```

## Recovery and uninstall

For account recovery, use the guarded `tools/recover-owner.py` utility only after making a backup of the data directory/database. Follow its own usage instructions; do not manually edit password hashes or security tables.

Uninstallation procedures are platform-specific. Removing application files/service registration is separate from deleting user data. **Deleting the data directory permanently removes local accounts, settings, keys, and application state.** Back it up first and only delete it when you intentionally want a full data wipe.
