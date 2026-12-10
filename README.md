<p align="center">
  <img src="src/web/assets/brand/brand-dark.svg" width="76" height="76" alt="RemotelyDEX logo">
</p>

<h1 align="center">RemotelyDEX</h1>

<p align="center">
  <strong>Self-hosted remote computer access and control — through your browser.</strong>
</p>

<p align="center">
  Manage a computer from another phone, tablet, laptop, desktop, or browser-capable device.<br>
  No dedicated client application is required on the device you connect from.
</p>

<p align="center">
  <a href="https://vaidantkukreja0934.github.io/RemotelyDEX/"><strong>Open interactive preview</strong></a>
  ·
  <a href="https://github.com/vaidantkukreja0934/RemotelyDEX/releases/latest">Download latest release</a>
  ·
  <a href="docs/PRODUCT-GUIDE.md">Product guide</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Release-v1.0.2-2563eb" alt="Release v1.0.2">
  <img src="https://img.shields.io/badge/License-MIT-64748b" alt="MIT License">
  <img src="https://img.shields.io/badge/Host-Linux%20%7C%20Windows%20%7C%20macOS-0f766e" alt="Linux, Windows and macOS hosts">
  <img src="https://img.shields.io/badge/Access-Browser--based-7c3aed" alt="Browser based access">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab" alt="Python 3.10 or newer">
</p>

---

## What is RemotelyDEX?

**RemotelyDEX is a self-hosted control centre for a computer you own or administer.** Install the host service on the computer you want to manage, then open its web interface from another device. The browser provides the control surface; the host runs the operating-system-specific components that perform desktop, terminal, monitoring, and system operations.

The project brings remote desktop, an interactive terminal, live system information, security controls, and an optional encrypted relay into one lightweight application. It is designed to work with private networks such as a LAN or Tailscale, while also offering an optional self-hosted relay for situations where a direct connection is not practical.

### One important distinction

| Role | What it means | Supported environments |
|---|---|---|
| **Access device** | The device you use to open and operate the RemotelyDEX interface. | Any phone, tablet, laptop, desktop, or other device with a compatible modern browser. |
| **Remote host** | The computer where RemotelyDEX is installed and whose desktop and system you want to manage. | Linux, Windows, and macOS, with operating-system-specific capabilities and permissions. |

The access device does **not** need to run Linux, Windows, or macOS. It only needs a compatible browser and network access to the host or relay. RemotelyDEX is browser-based and is not tied to a particular access-device category or operating system.

## Interactive preview

<p align="center">
  <a href="https://vaidantkukreja0934.github.io/RemotelyDEX/">
    <strong>Launch the RemotelyDEX interactive preview ↗</strong>
  </a>
</p>

The preview is a browser-based demonstration of the interface, layout, and interaction patterns. It is a **static demonstration**, not a live connection to a computer: it does not authenticate to your host, stream a real desktop, or execute terminal and system actions.

The preview is already configured for GitHub Pages and its deployment workflow completed successfully. You do not need to create a new preview. The source preview is also available in [preview/](preview/).

## What you can do

### Remote desktop
- View and interact with the remote host desktop through the browser using noVNC and the RFB protocol.
- Use adaptive quality profiles, reconnect handling, desktop locking, and view-only controls.
- Require host-owner approval before a remote desktop session is allowed.
- Use touch-oriented controls such as trackpad mode, pinch-to-zoom, and an on-screen shortcut bar on suitable devices.

### Interactive terminal
- Open an authenticated terminal in the browser using xterm.js.
- Use the host's native shell environment: POSIX PTY on Linux and macOS, and ConPTY/PowerShell or the supported fallback on Windows.
- Close active terminal sessions when access is revoked or an emergency lockdown is applied.

### System monitoring and controls
- Inspect live CPU, memory, network, disk, and service information.
- Run diagnostics and the built-in performance check.
- Use configured application shortcuts and host power controls.
- Require password and short-lived confirmation for sensitive power actions.

### Security and account management
- First-run owner setup using a one-time setup secret.
- Password authentication with scrypt password hashing and persistent rate limiting.
- Optional TOTP multi-factor authentication and WebAuthn passkeys.
- Session management, trusted devices, login history, and optional new-device notifications.
- Host-enforced desktop view-only mode, connection approval, and emergency lockdown.
- SQLite-backed account and application state, with a database backup endpoint.

### Optional encrypted relay
- Use a private LAN or VPN connection without enabling the public relay.
- When public access is needed, an optional self-hosted relay can connect the browser and host without requiring an inbound connection to the host.
- Relay mode is disabled by default. Its authenticated pairing and end-to-end encrypted transport are separate from the ordinary private-network connection path.

For the full feature and verification matrix, see [Feature completion](docs/FEATURE-COMPLETION.md).

## How connections work

Choose the connection method that matches your network:

1. **Private LAN:** open the host's address from a device on the same trusted network.
2. **Private VPN:** connect through a private VPN such as Tailscale. RemotelyDEX detects VPN interfaces for diagnostics and does not reconfigure your VPN.
3. **Direct HTTPS:** use a properly configured TLS reverse proxy when you need direct access over a wider network.
4. **Optional E2EE relay:** run a relay you control and enable public access only when you need it. Relay access is off by default.

Do not expose the application over an untrusted network using plain HTTP. Use Tailscale, a trusted private network, or HTTPS through a correctly configured reverse proxy. Read the [security threat model](docs/SECURITY-THREAT-MODEL.md) before enabling remote public access.

## Installation

Install RemotelyDEX on the **computer you want to control**. The browser device does not need a RemotelyDEX installation.

### Linux

    curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash

Or install from a cloned repository or release archive:

    bash dist/install-remotelydex.sh

### Windows

Run PowerShell:

    powershell -ExecutionPolicy Bypass -File .\dist\install-remotelydex.ps1

### macOS

Run Terminal:

    bash dist/install-remotelydex-macos.sh

On first launch, the installer prepares the application environment, initializes its local database, and displays a one-time setup code. Open the host URL in a browser, use that code to create the owner account, and then sign in.

Detailed platform instructions, storage locations, service management, and recovery steps are in the [Installation and upgrade guide](docs/INSTALL.md).

## Requirements and platform notes

### Host requirements
- Linux, Windows 10/11, or macOS.
- Python 3.10 or newer.
- Network connectivity between the access browser and the host, or a configured relay.
- Additional operating-system permissions may be required for desktop capture, input, power operations, and other privileged actions.

### Remote desktop requirements
- **Linux:** remote desktop capture uses x11vnc and requires an active X11 desktop session. Pure Wayland desktop capture is not currently supported by this path.
- **Windows:** native desktop capture and input use Windows APIs. Secure desktop and UAC screens are outside the normal user-session capture boundary.
- **macOS:** native desktop capture and input require the appropriate Screen Recording and Accessibility permissions.

### Browser requirements
Use a current browser with support for modern JavaScript modules, WebSockets, and Web Crypto. Passkey registration and authentication require a secure browser context (HTTPS or localhost) and a correctly configured relying-party origin.

## Testing and validation

The v1.0.2 release validation workflow completed successfully on all three GitHub-hosted CI platforms:

| CI runner | Automated checks | Result |
|---|---:|---|
| Ubuntu Linux | 215 | Passed |
| Windows | 191 | Passed |
| macOS | 191 | Passed |

The platform totals differ because some checks are specific to Linux installers or POSIX permissions, while some mock-x11vnc relay assertions apply only to the Linux backend. Those platform-inapplicable checks are explicitly skipped rather than treated as passing.

The automated suites cover cross-platform adapters, API and authentication behavior, relay and encryption flows, desktop authorization, branding assets, regression checks, and installer/upgrade/rollback behavior. See the [testing and validation report](docs/TESTING-AND-VALIDATION.md) for the exact scope and limitations.

**CI success is not the same as physical-device certification.** The Windows and macOS native implementations have passed their GitHub-hosted automated checks, but full validation on physical Windows and macOS computers has not yet been completed. Linux desktop capture, real hardware input, platform permission prompts, and network behavior should also be validated on the target machine and network.

## Safe upgrades and data preservation

Use the platform-specific upgrade script included in the release. The upgrade process is designed to verify application files, back up the previous application and database, preserve existing accounts and settings, and roll back the application if its post-upgrade health check fails.

Do not remove the RemotelyDEX data directory when upgrading. It contains the local account database and security state. See the [installation guide](docs/INSTALL.md) for the platform-specific paths and recovery procedure.

## Documentation

| Guide | Contents |
|---|---|
| [Product guide](docs/PRODUCT-GUIDE.md) | Product model, browser access, host roles, features, connection choices, and operational overview. |
| [Architecture](docs/ARCHITECTURE.md) | Backend, frontend, database, desktop transport, relay, and connection architecture. |
| [Installation and upgrades](docs/INSTALL.md) | Fresh installation, first-run setup, upgrade, rollback, service management, and recovery. |
| [Feature verification](docs/FEATURE-COMPLETION.md) | Feature-by-feature implementation and verification matrix. |
| [Testing and validation](docs/TESTING-AND-VALIDATION.md) | CI matrix, automated test scope, skipped checks, and what the results do and do not prove. |
| [Development history](docs/DEVELOPMENT-HISTORY.md) | Product direction and release milestones. |
| [Security threat model](docs/SECURITY-THREAT-MODEL.md) | Security boundaries, mitigations, and residual risks. |
| [Known limitations](docs/KNOWN-LIMITATIONS.md) | Current platform and environment limitations. |
| [Performance notes](docs/PERFORMANCE-REPORT.md) | Historical measurements and performance considerations. |
| [Changelog](CHANGELOG.md) | Release-by-release changes. |

## Project status

RemotelyDEX **v1.0.2** is published. The project includes the Linux implementation and the cross-platform Windows and macOS host implementations, together with the browser interface and optional relay architecture. Automated CI validation is recorded above; physical-device validation remains an explicit follow-up for platform-specific desktop behavior.

## License

RemotelyDEX is released under the [MIT License](LICENSE).
