# RemotelyDEX v1.0.3

<p align="center"><img src="src/web/assets/brand/brand-dark.svg" width="84" height="84" alt="RemotelyDEX logo"></p>
<p align="center"><strong>Self-hosted remote desktop, terminal and system control for Linux, Windows and macOS.</strong></p>

<p align="center">
<img src="https://img.shields.io/badge/Release-v1.0.3-2563eb" alt="Release v1.0.3">
<img src="https://img.shields.io/badge/License-MIT-blue" alt="MIT License">
<img src="https://img.shields.io/badge/Python-3.10%2B-3776AB" alt="Python 3.10+">
</p>

RemotelyDEX lets you access and manage a computer from a modern browser. It combines remote desktop, an interactive terminal, system monitoring, account security and guarded power controls in one self-hosted application. Connect over a trusted LAN or private VPN; an optional end-to-end encrypted relay is available when needed.

**Release:** [RemotelyDEX v1.0.3](https://github.com/vaidantkukreja0934/RemotelyDEX/releases/tag/v1.0.3)  
**Install:** [Installation and upgrade guide](docs/INSTALL.md)  
**Limitations:** [Known limitations](docs/KNOWN-LIMITATIONS.md)

## Features

- **Remote desktop:** browser viewer using noVNC/RFB. Linux uses x11vnc; Windows and macOS include native capture/input paths.
- **Remote terminal:** authenticated browser terminal backed by host operating-system terminal facilities.
- **System monitoring:** CPU, memory, disk, network and host diagnostics.
- **Account security:** first-run owner setup, password authentication, optional TOTP MFA, recovery codes and WebAuthn passkeys.
- **Session and desktop controls:** view-only mode, desktop lock, optional connection approval and guarded power actions.
- **Optional encrypted relay:** end-to-end encrypted browser-to-host sessions; relay mode is disabled by default.
- **Desktop workspace:** file browsing is part of the Desktop experience. There is no separate Files application or standalone file-sharing service.
- **Installable web app:** responsive browser interface and PWA support.

## Platform support and verification

| Host | Included implementation | Verification |
|---|---|---|
| Linux | x11vnc desktop integration, POSIX terminal, Linux monitoring and systemd user service | Linux tests and installer/upgrade checks passed; desktop use requires an active X11 session |
| Windows | Native capture/input path, terminal integration and PowerShell installer/upgrader | Hosted Windows CI job passed; physical Windows testing remains outstanding |
| macOS | CoreGraphics/CGEvent path, POSIX terminal and LaunchAgent installer/upgrader | Hosted macOS CI job passed; physical Mac testing remains outstanding |

The reported v1.0.3 GitHub Actions run completed successfully on Ubuntu, Windows and macOS hosted runners: [run 48802580966](https://github.com/vaidantkukreja0934/RemotelyDEX/actions/runs/48802580966). The Linux development run reported 11 suites and 299/299 checks passing. Automated tests do not certify every device, browser, driver or network.

## Quick installation

Use the corrected bootstrap from main. It downloads the published v1.0.3 release ZIP and verifies that ZIP against the release SHA256SUMS before running its installer. The application payload remains pinned to v1.0.3.

### Linux

On Debian, Ubuntu or Linux Mint, install prerequisites if needed:

~~~bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl
~~~

Then run:

~~~bash
curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash
~~~

### macOS

Install Python 3.10 or newer. Download RemotelyDEX-v1.0.3.zip from the [v1.0.3 release page](https://github.com/vaidantkukreja0934/RemotelyDEX/releases/tag/v1.0.3), verify its SHA-256 against SHA256SUMS, extract it, then run the macOS installer from the extracted folder:

~~~bash
bash dist/install-remotelydex-macos.sh
~~~

Screen Recording and Accessibility permissions are required for corresponding desktop features.

### Windows 10/11

1. Install Python 3.10 or newer.
2. Download RemotelyDEX-v1.0.3.zip and SHA256SUMS from the [v1.0.3 release page](https://github.com/vaidantkukreja0934/RemotelyDEX/releases/tag/v1.0.3).
3. Verify the ZIP's SHA-256 against the matching SHA256SUMS entry.
4. Extract the ZIP and open PowerShell in the extracted folder.
5. Run:

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dist\install-remotelydex.ps1
~~~

## First-time setup

1. Install RemotelyDEX on the computer you want to access.
2. Keep the one-time setup code printed by the installer private.
3. On that computer, open a browser at **http://127.0.0.1:8770**.
4. Enter the setup code and create the owner account.
5. Sign in and configure MFA/passkeys and desktop approval settings.

The default service bind address is localhost. To connect from another device, use a trusted private network/VPN or a correctly secured HTTPS reverse proxy. Do not expose the service directly to the public internet.

## Upgrading

Use the platform-specific v1.0.3 upgrade script:

- Linux: from the release checkout/archive, run **bash dist/remotelydex-upgrade.sh**. The verified bootstrap also supports **bash install.sh --upgrade**.
- macOS: **bash dist/remotelydex-macos-upgrade.sh**.
- Windows: **powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dist\remotelydex-upgrade.ps1**.

The upgrade workflow is designed to stage and verify the release, back up the application/database, preserve accounts and settings, run a health check and roll back if that check fails. Keep an independent backup and read [docs/INSTALL.md](docs/INSTALL.md) before upgrading.

**v1.0.3 E2EE pairing change:** fingerprint comparison now requires the full 64-hex-character SHA-256 fingerprint. Older 32-character pins fail closed and may need re-pinning. Verify a new fingerprint through a separate trusted channel before accepting it.

## Security and network model

- Optional relay is disabled by default.
- Prefer a private VPN or correctly configured HTTPS for remote access.
- WebAuthn requires HTTPS (or localhost) and matching relying-party ID/origin configuration.
- Keep setup codes, passwords, recovery codes, private keys and database backups secret.
- The relay forwards encrypted session envelopes; a compromised endpoint can still expose decrypted data.
- Read the [security threat model](docs/SECURITY-THREAT-MODEL.md) and [known limitations](docs/KNOWN-LIMITATIONS.md).

## Preview

[Open the interactive UI preview](preview/RemotelyDEX-Preview.html). It is a static demonstration and does not connect to a live host or perform real system operations.

## Repository layout

~~~text
.
├── install.sh
├── requirements.txt
├── requirements-dev.txt
├── dist/                 # Platform installers and upgraders
├── docs/                 # Product, installation, security and test documentation
├── preview/              # Static interactive UI preview
├── src/
│   ├── server/           # Backend and operating-system adapters
│   ├── relay/            # Optional encrypted WebSocket relay
│   └── web/              # Browser UI and PWA assets
├── tests/                # Automated tests
└── tools/                # Build and maintenance utilities
~~~

## Development tests

Install development dependencies in an isolated environment, then run the offline test files from the repository root:

~~~bash
python3 -m pip install -r requirements-dev.txt
export RDX_OFFLINE_TEST=1
for test_file in tests/test_*.py; do python3 "$test_file"; done
~~~

The platform-specific CI workflow also runs installer checks. See [docs/TESTING-AND-VALIDATION.md](docs/TESTING-AND-VALIDATION.md).

## Documentation

- [Installation and upgrade](docs/INSTALL.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Security threat model](docs/SECURITY-THREAT-MODEL.md)
- [Feature verification](docs/FEATURE-COMPLETION.md)
- [Testing and validation](docs/TESTING-AND-VALIDATION.md)
- [Performance notes](docs/PERFORMANCE-REPORT.md)
- [Known limitations](docs/KNOWN-LIMITATIONS.md)
- [Changelog](CHANGELOG.md)

## License

Released under the [MIT License](LICENSE).
