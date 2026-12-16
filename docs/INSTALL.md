# RemotelyDEX — Installation, Upgrade, Rollback & Recovery

This guide covers installing RemotelyDEX as a **host service**. A phone, tablet, or another computer can connect through a modern browser; those client devices do not need to run the host service.

> **Stable version:** The latest published release documented here is v1.0.4. Clone the `v1.0.4` tag for a stable installation. The `main` branch may contain unreleased changes.

## Host requirements

| Host OS | Requirements |
|---|---|
| Linux | Python 3.10+, systemd user session for the managed service, and an active X11 session plus `x11vnc` for remote desktop capture |
| Windows | Python 3.10+; installer creates a per-user Scheduled Task |
| macOS | Python 3.10+; installer creates a per-user LaunchAgent; grant Screen Recording and Accessibility permissions for desktop capture/input |

Linux Wayland-only sessions are not currently supported for remote desktop capture. Terminal, monitoring, and other features may have different platform capabilities; see [known limitations](KNOWN-LIMITATIONS.md).

## Get the source

Clone the stable release tag:

```bash
git clone --branch v1.0.4 --depth 1 https://github.com/vaidantkukreja0934/RemotelyDEX.git
cd RemotelyDEX
```

You can also download the source archive from the [v1.0.4 release page](https://github.com/vaidantkukreja0934/RemotelyDEX/releases/tag/v1.0.4).

## Linux installation

From the cloned project directory:

```bash
bash dist/install-remotelydex.sh
```

The self-extracting installer verifies its embedded payload checksum, stages the application, checks Python compatibility, preserves the existing data directory when present, and configures the `remotelydex` systemd user service.

Default locations:
- Application: `~/.local/share/remotelydex/app/`
- Data (database, accounts, settings, keys): `~/.local/share/remotelydex/data/`
- User service: `~/.config/systemd/user/remotelydex.service`
- Local web address: `http://127.0.0.1:8770`

For remote desktop capture on Linux, use an active X11 session and install `x11vnc` using your distribution's package manager if it is not already installed.

## Windows installation

1. Install Python 3.10 or newer. One option is `winget install Python.Python.3.12`.
2. Open PowerShell in the cloned RemotelyDEX project directory.
3. Run:

```powershell
powershell -ExecutionPolicy Bypass -File .\dist\install-remotelydex.ps1
```

Default locations:
- Application: `%LOCALAPPDATA%\RemotelyDEX\app`
- Data: `%LOCALAPPDATA%\RemotelyDEX\data`
- Background service: per-user Scheduled Task named `RemotelyDEX`

The host must run in an interactive user session for normal desktop capture and control. Windows secure/UAC desktop surfaces are not captured as ordinary user desktop content.

## macOS installation

1. Install Python 3.10 or newer. Homebrew example: `brew install python@3.12`.
2. Open Terminal in the cloned RemotelyDEX project directory.
3. Run:

```bash
bash dist/install-remotelydex-macos.sh
```

Default locations:
- Application: `~/Library/Application Support/RemotelyDEX/app`
- Data: `~/Library/Application Support/RemotelyDEX/data`
- Background service: `~/Library/LaunchAgents/com.remotelydex.server.plist`

Grant Screen Recording and Accessibility permissions to the Python/Terminal host process in **System Settings → Privacy & Security** when prompted.

## First-run setup

1. Open `http://127.0.0.1:8770` on the host.
2. Enter the one-time setup code printed by the installer.
3. If needed, run the host application's supported setup-secret display command shown by the installer.
4. Create the owner account and sign in.

The setup secret is intended only for initial owner creation. Keep it private; it is not a normal login password.

## Access from another device

- On the same network, open the host's reachable LAN address on port `8770`.
- For private remote access, use a VPN such as Tailscale and its host address.
- Do not expose the local HTTP service directly to the public internet. Use a trusted TLS reverse proxy or the optional relay configuration for remote access.

RemotelyDEX does not change your Tailscale configuration.

## Upgrade

Back up the data directory before upgrading. Run the platform-specific upgrader from the source version you intend to install.

**Linux**
```bash
bash dist/remotelydex-upgrade.sh
```

**Windows**
```powershell
powershell -ExecutionPolicy Bypass -File .\dist\remotelydex-upgrade.ps1
```

**macOS**
```bash
bash dist/remotelydex-macos-upgrade.sh
```

The upgrade scripts are designed to preserve the data directory and create an application backup. Their service restart and rollback mechanisms differ by platform. Read the script output and do not interrupt an upgrade while files are being staged or restored.

The development branch also contains an in-app update checker and one-click upgrade flow. Check the release notes before assuming that feature is included in a published release.

## Manual rollback

Use the backup created by the platform upgrader. Restore the previous application files from that backup using the matching platform procedure, then restart the service using the platform's service manager.

Do not restore an old database over a newer one unless the matching release's recovery instructions explicitly require it. Keep a separate copy of the data directory before any recovery attempt.

## Service management

**Linux**
```bash
systemctl --user status remotelydex
systemctl --user restart remotelydex
journalctl --user -u remotelydex -f
```

**Windows:** Use Task Scheduler to inspect the per-user `RemotelyDEX` task.

**macOS:** Inspect the `com.remotelydex.server` LaunchAgent in `~/Library/LaunchAgents` and use `launchctl` as appropriate for the current logged-in user.

## Optional relay service

The standalone relay is optional and is not required for LAN or private VPN access. If you choose to self-host it, deploy `src/relay/relay_server.py` behind a TLS reverse proxy, configure its public URL and allowed origins, and follow the [architecture](ARCHITECTURE.md) and [security](SECURITY-THREAT-MODEL.md) guides. Do not expose an unencrypted relay endpoint to untrusted networks.

## Account recovery

Use the guarded recovery utility only after making a separate copy of the database and reading its help/output:

```bash
python tools/recover-owner.py --help
```

Do not experiment on the only copy of the live database.

## Uninstallation

Uninstalling the application and deleting user data are separate actions. Stop/disable the host service using the platform's service manager, then remove the application files using the platform-specific paths above.

**Keep the data directory unless you intentionally want to permanently delete the account database, settings, and cryptographic keys.** Make a backup before deleting it. Do not run broad recursive deletion commands copied from an unrelated installation path.
