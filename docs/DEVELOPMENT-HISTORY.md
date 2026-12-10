# RemotelyDEX — Development and Release History

This document records the product's development direction and the purpose of each published release. It is a project history, not a claim that every capability has been physically validated on every device.

## Product direction

RemotelyDEX was developed as a lightweight, self-hosted way to reach and manage a computer through a browser. The guiding separation is:

- the **host** runs the service and operating-system integration;
- the **browser client** is the access surface and can run on a different device and operating system;
- optional network infrastructure provides private or relayed connectivity without making a public relay mandatory.

The project keeps its existing Linux behavior while adding native host adapters for Windows and macOS. The browser interface remains shared rather than requiring a separate client application for each access-device platform.

## Release milestones

### v1.0.0 — Initial public release

The first public release established the Linux-focused browser remote-control foundation:

- browser remote desktop using x11vnc and noVNC;
- interactive browser terminal using xterm.js;
- host monitoring and system controls;
- account authentication and security foundations;
- optional encrypted relay architecture;
- MIT-licensed public source release.

### v1.0.1 — Installer and operational hardening

The next release focused on making installation and operation more predictable:

- Python 3.10+ preflight checks for installers and upgraders;
- clearer checks for venv and ensurepip availability before installation changes;
- structured desktop-session diagnostics and X11/Wayland guidance;
- GitHub Pages preview deployment workflow;
- README and installation guidance corrections.

### v1.0.2 — Cross-platform host expansion

The v1.0.2 release added native host support paths for Windows and macOS while retaining the shared browser interface and Linux implementation:

- shared OS adapter layer with Linux, Windows, and macOS implementations;
- Windows native desktop capture/input integration and Windows terminal support;
- macOS native desktop capture/input integration and POSIX terminal support;
- platform-specific installers and in-place upgraders;
- cross-platform GitHub Actions CI on Ubuntu, Windows, and macOS;
- continued use of the browser desktop viewer, authentication, authorization, and optional E2EE relay architecture.

The Windows and macOS code passed the release's hosted CI checks. Physical validation on actual Windows and macOS computers remains outstanding and is documented in [TESTING-AND-VALIDATION.md](TESTING-AND-VALIDATION.md).

## Compatibility and data-preservation principle

The cross-platform expansion was designed to preserve the established Linux application path rather than replace it with a separate product. Upgrades are intended to preserve the existing account database and application data. The platform-specific upgrade scripts back up the prior application/database and include rollback behavior when the post-upgrade health check fails.

Always follow the current platform-specific [installation and upgrade guide](INSTALL.md). Do not delete the runtime data directory during an in-place upgrade.

## Development data versus release content

Temporary test databases, synthetic accounts, CI setup secrets, local archives, caches, virtual environments, and machine-specific settings are development/runtime data. They are not product features and should not be committed as user data.

The interactive preview is intentionally a demonstration. It is not the production service and contains no real user account or host telemetry.

## Current published baseline

- Current release: **v1.0.2**
- Source repository: [github.com/vaidantkukreja0934/RemotelyDEX](https://github.com/vaidantkukreja0934/RemotelyDEX)
- Releases: [GitHub Releases](https://github.com/vaidantkukreja0934/RemotelyDEX/releases)
- Interactive preview: [GitHub Pages](https://vaidantkukreja0934.github.io/RemotelyDEX/)
