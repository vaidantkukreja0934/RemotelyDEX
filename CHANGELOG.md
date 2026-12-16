# Changelog

All notable changes to RemotelyDEX are documented here. Release entries describe published versions; the Unreleased section describes changes on `main` that are not part of the v1.0.4 release archive.

## [Unreleased]

### Added
- In-app GitHub update checking and a one-click upgrade flow in Settings.

### Changed
- Improved terminal rendering and font alignment for consistent block glyphs.
- Improved terminal touch interaction, including two-finger scrolling and text selection.
- Refined remote desktop toolbar layout, responsive controls, and view transitions.
- Refreshed the GitHub Pages preview and README presentation.

### Fixed
- Improved WebAuthn challenge handling and compatibility with Tailscale Serve/Funnel origins.
- Improved MFA login field preservation and proxy-port handling.
- Enabled the PWA fullscreen fallback.
- Fixed terminal disconnect handling and several touch/selection interaction regressions.
- Refreshed branded icons and cache-busting for web assets and installer downloads.

## [1.0.4] - 2026-12-11

### Added
- Cross-platform host installers and upgrade scripts for Linux, Windows, and macOS.
- Native Windows and macOS desktop/terminal adapters alongside the Linux implementation.
- Cross-platform CI coverage for Ubuntu, Windows, and macOS.
- GitHub Pages interactive preview.

### Changed
- Improved custom wallpaper URL handling and iPadOS Photo Library image transcoding.
- Terminal tabs reuse the lowest available number after a tab is closed.
- Terminal sessions remain active when switching between tabs.
- Mute/Unmute invalidates cached audio state immediately and updates the UI without a full render.
- Updated release README, preview, and documentation.

### Fixed
- Custom wallpaper upload and preview behavior across desktop and mobile browsers.

## [1.0.3] - 2026-12-11

### Fixed
- Remote desktop lifecycle handling when switching views, resizing, or changing toolbar settings.
- Live UI state synchronization for monitoring and quick actions.
- Custom wallpaper upload validation, content-type handling, atomic writes, and persistence.
- Wallpaper loading and visual transition glitches.

## [1.0.2] - 2026-12-10 (Release Candidate)

### Added
- Cross-platform OS adapter layer for Linux, Windows, and macOS.
- Native Windows and macOS remote desktop bridge and terminal support.
- Windows and macOS installers and upgraders.
- Cross-platform CI and tests.

### Changed
- Bumped release version to 1.0.2 across application components and installers.
- Preserved existing Linux functionality, authentication, MFA/Passkeys, relay support, and database compatibility.

## [1.0.1] - 2026-12-10

### Added
- Python version preflight checks in installer and upgrade scripts.
- Structured desktop-session diagnostics.
- GitHub Pages preview workflow.

## [1.0.0] - 2026-12-10

### Added
- Initial public release under the MIT License.
- Self-hosted browser-accessible remote desktop, terminal, system monitoring, MFA/Passkeys, and optional E2EE relay.
