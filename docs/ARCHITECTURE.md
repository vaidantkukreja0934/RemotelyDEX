# RemotelyDEX v1.0.3 — Architecture

## 1. Overview

RemotelyDEX is a self-hosted host-management application. A Python service runs on the computer being accessed; a browser provides the user interface. The service exposes authenticated APIs and WebSockets for desktop, terminal, monitoring and guarded host actions.

The architecture is intentionally compact: a Python application, SQLite for local state, browser-native JavaScript/CSS and operating-system adapters. The optional relay is a separate component and is not required for private-network deployments.

## 2. Main components

| Component | Responsibility |
|---|---|
| Host application | ASGI application, authentication, API routes, WebSocket lifecycle and coordination |
| SQLite database | Owner account, sessions, preferences, MFA state, approvals and persistent application state |
| Browser application | Responsive UI, remote desktop viewer, terminal, monitoring and PWA shell |
| Linux adapter | Linux telemetry, system integration and X11/x11vnc desktop path |
| Windows adapter | Windows telemetry, system integration and native desktop/terminal paths |
| macOS adapter | macOS telemetry, system integration and native desktop/terminal paths |
| Optional relay | Authenticated WebSocket rendezvous and forwarding of end-to-end encrypted session envelopes |
| Installer/upgrader | Platform installation, service setup, staged upgrades, backup and rollback |

## 3. Request and session model

The browser authenticates to the host and receives a session cookie. Mutating requests use CSRF and origin protections. WebSocket connections use the authenticated session/ticket path and are subject to session revocation.

Sensitive operations use additional authorization or step-up verification. Desktop access can be governed by host-enforced view-only/lock state and optional owner approval. Session validity has idle and absolute limits. Revoking a session must invalidate its associated access paths, including relay and active interactive streams.

## 4. Platform adapters

| Host | Monitoring and OS integration | Terminal | Desktop |
|---|---|---|---|
| Linux | Linux telemetry and service integration | POSIX PTY | x11vnc with browser noVNC/RFB; active X11 session required |
| Windows | Win32 telemetry and system integration | Supported ConPTY/PowerShell path | Native capture/input implementation and RFB bridge |
| macOS | Darwin telemetry and launchd integration | POSIX PTY | CoreGraphics capture and CGEvent input through native RFB bridge |

The host application selects the adapter. The browser does not install or choose it.

## 5. Remote desktop data path

The browser desktop viewer uses noVNC and RFB.

- Linux integrates with a local x11vnc process.
- Windows and macOS use the native RFB implementation and operating-system capture/input APIs.
- Host-side filtering enforces view-only and desktop-lock restrictions.
- Optional owner approval is enforced by the host.
- Frame updates and connection cleanup are managed per viewer/session. Resource use depends on resolution, screen activity, quality and viewer count.

## 6. Terminal data path

The browser uses xterm.js over an authenticated WebSocket. The host creates a platform terminal session: POSIX PTY on Linux/macOS and the supported ConPTY/PowerShell path on Windows. Session revocation and emergency lockdown close associated interactive sessions.

## 7. Monitoring

Host metrics are sampled by the backend and served to authenticated browser clients. Sampling and cache intervals vary with monitoring demand so expensive collectors do not need to run continuously. Multiple consumers should reuse shared samples rather than independently scanning the host.

Metrics are operational guidance, not a replacement for a dedicated monitoring system or hardware diagnostic tool.

## 8. Optional encrypted relay

Private LAN/VPN access does not require the relay. When enabled, the host establishes an authenticated outbound connection, a browser obtains a short-lived scoped ticket, and the relay pairs the authorized connections. The browser and host establish their end-to-end cryptographic session; the relay forwards encrypted envelopes.

The relay is a transport component, not an authentication replacement. Host/browser identity verification, session authorization, ticket expiry and revocation remain essential.

## 9. Data and upgrade boundaries

Application code and runtime data are separate. The SQLite database and local security material belong to the configured data directory, not the source checkout. Upgrade scripts stage application code, preserve runtime data and provide rollback behaviour.

Never replace a live SQLite database by copying an old main database file without accounting for WAL state. Keep an independent backup before upgrades and recovery operations.

## 10. Product scope

Desktop workspace file browsing belongs inside the Desktop experience. v1.0.3 does not provide a separate Files application or standalone file-sharing service.

The GitHub Pages preview is a static UI demonstration; it does not connect to a host or perform real operating-system actions.
