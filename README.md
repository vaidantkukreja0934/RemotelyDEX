<p align="center">
  <img src="src/web/assets/brand/brand-light.svg" width="88" height="88" alt="RemotelyDEX logo" />
</p>

<h1 align="center">RemotelyDEX</h1>

<p align="center">
  <strong>Your computer. Your connection. Your control.</strong><br />
  A self-hosted remote computer control centre that works from a browser on desktop, tablet, and phone.
</p>

<p align="center">
  <a href="https://github.com/vaidantkukreja0934/RemotelyDEX/releases/latest"><img src="https://img.shields.io/github/v/release/vaidantkukreja0934/RemotelyDEX?display_name=tag&label=latest%20release" alt="Latest release" /></a>
  <a href="https://github.com/vaidantkukreja0934/RemotelyDEX/actions/workflows/ci.yml"><img src="https://github.com/vaidantkukreja0934/RemotelyDEX/actions/workflows/ci.yml/badge.svg?branch=main" alt="Cross-platform CI" /></a>
  <a href="https://github.com/vaidantkukreja0934/RemotelyDEX/actions/workflows/pages.yml"><img src="https://github.com/vaidantkukreja0934/RemotelyDEX/actions/workflows/pages.yml/badge.svg?branch=main" alt="GitHub Pages preview" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-555" alt="MIT license" /></a>
</p>

<p align="center">
  <a href="https://vaidantkukreja0934.github.io/RemotelyDEX/">Try the interactive preview</a> ·
  <a href="#quick-start">Install</a> ·
  <a href="docs/INSTALL.md">Documentation</a> ·
  <a href="https://github.com/vaidantkukreja0934/RemotelyDEX/releases">Releases</a>
</p>

---

**Jump to:** [Features](#explore-remotelydex) · [Quick start](#quick-start) · [Updates](#updating-safely) · [Architecture](#how-the-pieces-fit-together) · [Documentation](#documentation) · [Changelog](CHANGELOG.md) · [Testing](#testing) · [Contributing](#help-bugs-and-contributions)

RemotelyDEX gives you a private way to reach and manage your own computer. Open its web interface from another device to use remote desktop, work in terminal sessions, monitor system activity, and access protected computer controls.

It is designed to be self-hosted: **you run the host, you own the data, and you choose how remote connections are made.**

> **Release note:** The latest published release is **v1.0.4**. The `main` branch may contain additional work that has not yet been included in a published release. Use the Releases page for stable downloads.

## Explore RemotelyDEX

<p align="center">
  <a href="https://vaidantkukreja0934.github.io/RemotelyDEX/"><strong>Open the interactive product preview →</strong></a>
</p>

The preview is a static UI demonstration. It does not connect to a computer, run commands, or create an account.

<details>
<summary><strong>What can I do with it?</strong></summary>

| Area | What it provides |
|---|---|
| Remote Desktop | Browser-based screen viewing and control, with view-only and connection-approval options where configured |
| Terminal | Authenticated terminal sessions with multiple tabs |
| Monitoring | CPU, memory, storage, network, services, and diagnostics |
| Computer controls | Supported lock, mute, sleep, restart, and shutdown actions with confirmation safeguards |
| Account security | First-run setup, password authentication, optional TOTP MFA, passkeys/WebAuthn, sessions, and recovery codes |
| Remote connectivity | Private LAN/Tailscale access, or optional public access through a separately configured relay |
| Personalization | Light/dark/automatic themes, accent settings, and custom wallpapers |
| Desktop experience | Desktop-oriented workspace and Nemo integration within the Desktop experience |
| Mobile access | Responsive browser UI and installable PWA support on compatible browsers |

</details>

<details>
<summary><strong>How does remote access work?</strong></summary>

RemotelyDEX has two connection approaches:

1. **Private connection:** Use your local network or a private VPN such as Tailscale. This is independent of the optional relay.
2. **Optional relay connection:** The separately configured relay forwards encrypted session traffic. It is disabled by default and requires setup.

A public URL alone does not grant access. RemotelyDEX still requires account authentication and the configured session protections.

For security boundaries and deployment guidance, read the [security threat model](docs/SECURITY-THREAT-MODEL.md).

</details>

## Quick start

RemotelyDEX supports Linux, Windows, and macOS as host platforms, subject to the requirements below. Other devices can connect through a modern browser; they do not need to run the host service.

**Requirements:** Python 3.10 or newer. Linux remote desktop capture currently requires an active X11 session. See [known limitations](docs/KNOWN-LIMITATIONS.md) before installing.

### 1. Get the stable source

The latest published stable release is v1.0.4. Clone that tag to avoid accidentally installing unreleased `main` branch changes:

```bash
git clone --branch v1.0.4 --depth 1 https://github.com/vaidantkukreja0934/RemotelyDEX.git
cd RemotelyDEX
```

### 2. Install on your host

<details open>
<summary><strong>🐧 Linux (Ubuntu, Debian, Linux Mint)</strong></summary>

```bash
bash dist/install-remotelydex.sh
```

The installer checks and stages the application, preserves the existing data directory during an in-place install, configures the user service, and prints the first-run setup code when needed.

Service commands:

```bash
systemctl --user status remotelydex
systemctl --user restart remotelydex
journalctl --user -u remotelydex -f
```

Linux remote desktop capture requires an active X11 desktop session and `x11vnc`. Pure Wayland capture is not currently supported.

</details>

<details>
<summary><strong>🪟 Windows (PowerShell)</strong></summary>

Install Python 3.10+ first. For example:

```powershell
winget install Python.Python.3.12
```

From the cloned RemotelyDEX directory, open PowerShell and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\dist\install-remotelydex.ps1
```

The installer stores application data under `%LOCALAPPDATA%\RemotelyDEX\data` and configures the RemotelyDEX Scheduled Task.

</details>

<details>
<summary><strong>🍎 macOS (Terminal)</strong></summary>

Install Python 3.10+ (Homebrew example):

```bash
brew install python@3.12
```

From the cloned RemotelyDEX directory, run:

```bash
bash dist/install-remotelydex-macos.sh
```

The installer stores application data under `~/Library/Application Support/RemotelyDEX/data` and configures a LaunchAgent. Grant Screen Recording and Accessibility permissions when macOS requests them for desktop capture and input.

</details>

### 3. Finish first-time setup

1. Open **http://127.0.0.1:8770** on the host computer.
2. Enter the one-time setup code printed by the installer.
3. Create the owner account and sign in.
4. Connect from another device using the host's reachable LAN or private VPN address.

Keep the setup code private. It is intended for initial owner creation, not routine sign-in.

## Updating safely

Use the upgrader that matches the host platform from the same source version you intend to install:

<details>
<summary><strong>Show upgrade commands</strong></summary>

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

Back up your data directory before upgrades. The platform upgraders preserve the data directory and include platform-specific backup/rollback behavior; read [upgrade and recovery details](docs/INSTALL.md) before proceeding.

</details>

The in-app update checker and one-click upgrade flow are present on the development branch; availability in a stable release depends on the release notes for that version.

## How the pieces fit together

```mermaid
flowchart LR
    A[Browser / PWA] -->|Private LAN or VPN| B[RemotelyDEX Host]
    A -->|Optional encrypted relay| C[Relay Service]
    C -->|Encrypted session traffic| B
    B --> D[Desktop Session]
    B --> E[Terminal]
    B --> F[Monitoring and Controls]
    B --> G[Local Account and Settings Data]
```

The relay is optional. Direct/private access does not require it.

## Documentation

| Guide | What you'll find |
|---|---|
| [Installation, upgrades & recovery](docs/INSTALL.md) | Host setup, first run, platform-specific upgrade and recovery steps |
| [Architecture](docs/ARCHITECTURE.md) | Server, browser UI, desktop, terminal, and relay design |
| [Security threat model](docs/SECURITY-THREAT-MODEL.md) | Assets, trust boundaries, mitigations, and residual risks |
| [Feature matrix](docs/FEATURE-COMPLETION.md) | Implemented feature overview |
| [Performance guide](docs/PERFORMANCE-REPORT.md) | Runtime characteristics and quality profiles |
| [Known limitations](docs/KNOWN-LIMITATIONS.md) | Platform requirements and current constraints |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Common connection, desktop, terminal, and upgrade problems |
| [Changelog](CHANGELOG.md) | Published release history and unreleased development changes |

## Testing

For the current test commands and environment flags, see the [CI workflow](.github/workflows/ci.yml). A local smoke run can use:

```bash
python -m pip install -r requirements.txt
RDX_OFFLINE_TEST=1 RDX_DRY_POWER=1 RDX_NATIVE_RFB_TEST=1 python tests/test_cross_platform.py
```

The complete CI workflow runs additional API, security, relay, branding, regression, and platform-specific installer checks. A local partial run is not a substitute for the full matrix.

## Help, bugs, and contributions

- **Bug reports:** [Open an issue](https://github.com/vaidantkukreja0934/RemotelyDEX/issues/new/choose)
- **Feature ideas:** [Open an issue](https://github.com/vaidantkukreja0934/RemotelyDEX/issues/new/choose)
- **Security reports:** Read [SECURITY.md](SECURITY.md) before disclosing a vulnerability.
- **Contributing:** Read [CONTRIBUTING.md](CONTRIBUTING.md).
- **Community expectations:** [Code of Conduct](CODE_OF_CONDUCT.md).

## License

RemotelyDEX is released under the [MIT License](LICENSE).
