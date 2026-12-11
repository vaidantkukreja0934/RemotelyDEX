# RemotelyDEX v1.0.3 — Installation and Upgrade Guide

This guide installs RemotelyDEX on the computer you want to access. You do not install the host application on the phone, tablet or browser device used to connect.

- Release: [RemotelyDEX v1.0.3](https://github.com/vaidantkukreja0934/RemotelyDEX/releases/tag/v1.0.3)
- Host operating systems: Linux, Windows 10/11 and macOS
- Minimum Python: 3.10
- Default local address: http://127.0.0.1:8770

## 1. Before you begin

You need a supported host operating system, Python 3.10 or newer, permission to install a user-level service, and a modern browser for first-run setup. For remote access, plan to use a trusted private network/VPN or a correctly configured HTTPS reverse proxy.

The service defaults to localhost. Do not expose port 8770 directly to the public internet.

## 2. Linux

On Debian, Ubuntu and Linux Mint, install prerequisites:

~~~bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl
~~~

Run the corrected bootstrap from the main branch. It downloads the v1.0.3 release ZIP and verifies that archive against the release SHA256SUMS before extracting or running the platform script:

~~~bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
~~~

The bootstrap script is maintained on main; the application payload remains the published v1.0.3 release. It verifies the ZIP (not a separately downloaded raw script) and refuses to continue if verification fails.

To upgrade an existing installation using the same verified v1.0.3 payload:

~~~bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/v1.0.3/install.sh | bash -s -- --upgrade
~~~

Alternatively, from a trusted v1.0.3 checkout or extracted release archive:

~~~bash
bash dist/install-remotelydex.sh
bash dist/remotelydex-upgrade.sh
~~~

The Linux installer configures a systemd user service when available and attempts to enable user lingering. If lingering is unavailable or disallowed, follow the installer's message and your distribution's systemd policy.

**Linux desktop requirement:** the Linux desktop path uses x11vnc and requires an active X11 session. Pure Wayland capture is not supported by this path.

## 3. Windows 10/11

1. Install Python 3.10 or newer.
2. Open the [v1.0.3 release page](https://github.com/vaidantkukreja0934/RemotelyDEX/releases/tag/v1.0.3).
3. Download RemotelyDEX-v1.0.3.zip and SHA256SUMS.
4. Verify the ZIP in PowerShell:

~~~powershell
Get-FileHash .\RemotelyDEX-v1.0.3.zip -Algorithm SHA256
~~~

Compare the result with the RemotelyDEX-v1.0.3.zip entry in SHA256SUMS. Do not proceed if it differs.
5. Extract the ZIP, open PowerShell in the extracted directory and run:

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dist\install-remotelydex.ps1
~~~

The installer configures the supported Windows scheduled-task startup mechanism.

To upgrade:

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dist\remotelydex-upgrade.ps1
~~~

## 4. macOS

Install Python 3.10 or newer. If you use Homebrew:

~~~bash
brew install python@3.12
~~~

Download RemotelyDEX-v1.0.3.zip and SHA256SUMS from the [v1.0.3 release page](https://github.com/vaidantkukreja0934/RemotelyDEX/releases/tag/v1.0.3). Verify the archive hash, extract it, open Terminal in the extracted folder and run:

~~~bash
bash dist/install-remotelydex-macos.sh
~~~

Grant Screen Recording and Accessibility permissions when macOS requests them for desktop capture/input.

To upgrade from a trusted release checkout/archive:

~~~bash
bash dist/remotelydex-macos-upgrade.sh
~~~

The macOS installer configures a user LaunchAgent. Background behaviour depends on macOS account/session state.

## 5. First-run owner setup

After installation:

1. Open a browser on the host computer.
2. Visit **http://127.0.0.1:8770**.
3. Enter the one-time setup code printed by the installer.
4. Create the owner username and password.
5. Sign in and configure TOTP MFA, recovery codes and/or passkeys.

Keep the setup code private. It is only for initial owner creation.

## 6. Connecting from another device

The service binds to localhost by default. For remote access, use a trusted private VPN, trusted LAN or correctly configured HTTPS reverse proxy. Configure allowed hosts and WebAuthn relying-party settings to match the address used by the browser.

Optional E2EE relay mode is separate and disabled by default. Configure it deliberately; it is not a substitute for host authentication or safe network configuration.

## 7. In-place upgrades

Before upgrading:

- Read the target release notes.
- Keep an independent backup of the runtime data directory and database.
- Ensure sufficient free disk space.
- Do not run simultaneous upgrades or interrupt an upgrade in progress.

Use the platform-specific upgrade command above. The v1.0.3 upgrade workflow is designed to stage and verify the new application, back up the existing application/database, preserve accounts and settings, run a health check and roll back if that health check fails.

A scripted rollback is not a substitute for an independent backup. If an upgrade reports an error, preserve its output and investigate before retrying.

### v1.0.3 relay fingerprint change

v1.0.3 requires the full 64-hex-character SHA-256 host fingerprint. Older 32-character pins fail closed. Existing relay-paired browsers may ask to re-pin. Compare the new fingerprint with the host through a separate trusted channel before accepting it.

## 8. Data and uninstall considerations

The SQLite database and local security material are stored separately from application code. Removing application files does not necessarily remove runtime data. Before uninstalling, identify the actual data directory and make a secure backup if you need to retain accounts or settings. Stop/remove the platform service before deliberately removing application or data directories.

## 9. Troubleshooting

- **Local page does not open:** confirm installation completed, the service is running and port 8770 is available.
- **Setup code rejected:** confirm you are using the current code and that owner setup has not already completed.
- **Linux desktop unavailable:** confirm an active X11 session and x11vnc.
- **macOS desktop unavailable:** review Screen Recording and Accessibility permissions.
- **Passkey setup fails:** use HTTPS or localhost and verify RP ID/origin configuration.
- **Relay requests a new fingerprint:** verify it out of band before re-pinning.
- **Upgrade rolls back:** preserve logs and backups; do not repeatedly retry without identifying the failure.

See [KNOWN-LIMITATIONS.md](KNOWN-LIMITATIONS.md) and [SECURITY-THREAT-MODEL.md](SECURITY-THREAT-MODEL.md).
