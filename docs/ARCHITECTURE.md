# RemotelyDEX Architecture

This document describes the current repository architecture. Features added to `main` after the v1.0.4 tag may not be present in the published v1.0.4 archive.

## 1. High-level architecture

RemotelyDEX is a self-hosted, browser-first remote computer control platform.

- **Backend (`src/server/`)**: FastAPI and Uvicorn application for authentication, desktop access, terminal sessions, monitoring, diagnostics, settings, and guarded computer actions.
- **Database**: Embedded SQLite database in WAL mode. The data directory contains account and security-sensitive state and must be backed up and protected.
- **Frontend (`src/web/`)**: Browser application built from native web assets, with vendored noVNC and xterm.js components.
- **Optional relay (`src/relay/relay_server.py`)**: Separate WebSocket relay and public access portal. It is optional and disabled by default; it forwards opaque encrypted session envelopes rather than acting as a general-purpose file service.

## 2. Host and client roles

The host runs the RemotelyDEX service on a supported Linux, Windows, or macOS computer. Other devices use a modern browser or install the web app where the browser supports PWA installation.

The host implementation is platform-adapted:
- Linux remote desktop capture uses an active X11 session and `x11vnc`.
- Windows and macOS use their native desktop adapters and require an interactive desktop session and applicable OS permissions.
- Terminal and monitoring behavior is implemented through platform-specific adapters where needed.

Nemo integration belongs to the Desktop experience. RemotelyDEX does not provide a separate standalone Files/file-sharing product or Files API.

## 3. Connection methods

1. **Private LAN/VPN access:** Connect over a trusted local network or private VPN such as Tailscale/WireGuard. RemotelyDEX detects VPN interfaces for status display; it does not configure or manage the VPN.
2. **Optional public access:** Public access is disabled by default. Depending on deployment configuration, the host may use direct HTTPS behind a reverse proxy or the separately deployed encrypted relay.

A public URL is not an authentication credential. Account authentication and session checks remain required.

## 4. Optional encrypted relay data path

```text
Browser application
  <-> browser E2EE adapter (ECDH P-256, HKDF-SHA256, AES-256-GCM)
  <-> optional relay (opaque encrypted envelope forwarding and ticket checks)
  <-> host relay client (host identity authentication and E2EE session)
  <-> host-side desktop/terminal services
```

The relay is not required for LAN or private VPN connections. Relay setup requires a public URL, TLS termination, and correctly configured allowed origins. Review the [security threat model](SECURITY-THREAT-MODEL.md) before enabling it.

## 5. Runtime and process model

The server uses a single Uvicorn worker because live WebSocket tickets, desktop viewer state, and terminal session objects are maintained in process memory. Do not deploy multiple workers behind a load balancer unless the application is redesigned to share that state safely.

SQLite WAL is used for application state. Protect the complete data directory, including database sidecar files and cryptographic material, when backing up or moving an installation.

## 6. Desktop transport

The browser uses noVNC/RFB for remote desktop interaction. The host adapter provides the platform-specific capture and input path. Quality profiles and touch/trackpad controls tune the browser experience; actual performance depends on host hardware, desktop resolution, encoding, network latency, and browser capabilities.

The project does not currently use WebRTC as its primary desktop transport.
