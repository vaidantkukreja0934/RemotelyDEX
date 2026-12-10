# RemotelyDEX v1.0.2 — Architecture

## 1. System model: browser client and remote host

RemotelyDEX has two distinct sides:

- **Browser client:** the user-facing web application. It can be opened from a phone, tablet, laptop, desktop, or another device with a compatible modern browser. The client device does not need to run the same operating system as the host.
- **Remote host:** the computer where RemotelyDEX is installed. The host runs the Python service and its operating-system adapter, stores local application data, and performs the native desktop, terminal, monitoring, and system operations.

The browser client is shared across supported host platforms. Native capabilities and permissions are determined by the remote host operating system.

## 2. High-level components

- **Backend (src/server/):** modular FastAPI + Uvicorn application, including configuration, database, security, WebAuthn, E2EE, monitoring, desktop, terminal, public access, relay client, and application entry point.
- **OS adapters (src/server/os_adapters/):** platform-specific host integration for Linux, Windows, and macOS behind a shared application-facing interface.
- **Database:** local SQLite database in WAL mode for accounts, sessions, events, settings, and related state. Runtime data is stored separately from the application program files.
- **Frontend (src/web/):** browser application built from HTML, CSS, and JavaScript modules, with noVNC and xterm.js for remote desktop and terminal interfaces.
- **Native RFB implementation (src/server/rfb_native.py):** host-side RFB server path used by the Windows and macOS native desktop implementations.
- **Optional relay (src/relay/relay_server.py):** standalone WebSocket relay for public-access deployments. It is not required for LAN or private VPN use and is disabled by default.

## 3. Operating-system adapter model

The shared backend selects the host adapter for the operating system on which it is running.

| Host | System integration | Terminal | Desktop capture/input |
|---|---|---|---|
| Linux | Linux telemetry and service/power integration | POSIX PTY | x11vnc + noVNC/RFB; active X11 session required |
| Windows | Win32 telemetry and system integration | ConPTY/PowerShell path with supported fallback | Native Windows capture and input implementation |
| macOS | Darwin telemetry and launchd/system integration | POSIX PTY | Native CoreGraphics capture and CGEvent input |

The access browser does not select or need to install these adapters. They are part of the host service.

## 4. Connection paths

### Private network path

A browser can connect directly to the host over a trusted LAN or private VPN. Tailscale/WireGuard interfaces are detected for diagnostics; RemotelyDEX does not rewrite or take ownership of the user's VPN configuration.

### Direct HTTPS path

A reverse proxy such as Caddy or Nginx can terminate TLS and forward requests to the local RemotelyDEX service. Correct host/origin configuration is required for browser security features such as WebAuthn.

### Optional relay path

When enabled, the host establishes an outbound connection to the relay. Browser clients authenticate and obtain a short-lived ticket. The relay pairs the host and client and forwards encrypted envelopes; the host and browser perform the end-to-end session cryptography. The relay is optional and public access is off by default.

## 5. Remote desktop path

The browser desktop viewer uses noVNC and the RFB protocol. On Linux, the application integrates with x11vnc on the host. Windows and macOS use the native RFB implementation and their respective platform capture/input APIs.

Host-side authorization remains important regardless of transport. View-only mode, desktop lock, and optional owner approval are enforced by the host-side session path.

## 6. Terminal path

The browser terminal uses xterm.js and an authenticated WebSocket. The host creates a platform-native terminal process/session: POSIX PTY on Linux and macOS, and the supported ConPTY/PowerShell path on Windows. Session revocation and emergency lockdown close active terminal connections.

## 7. Security boundaries

The main boundaries are:

1. Browser to host over LAN, private VPN, or HTTPS.
2. Browser to relay to host when optional relay mode is enabled.
3. Host application process to the underlying operating system.
4. Authenticated user session to desktop, terminal, and sensitive system actions.

Authentication, origin validation, CSRF protections, session revocation, host-side desktop authorization, and guarded power operations protect these boundaries. See [SECURITY-THREAT-MODEL.md](SECURITY-THREAT-MODEL.md).

## 8. Data and upgrade boundaries

The application code and runtime data are stored separately. The SQLite database and local security state belong to the runtime data directory. Upgrade scripts are designed to back up the previous application/database, preserve existing data, and roll back the application if health checks fail. The exact paths vary by host platform; see [INSTALL.md](INSTALL.md).
