# RemotelyDEX — Product Guide

## 1. Product overview

RemotelyDEX is a self-hosted remote computer access and management application. It places a web interface in front of a service installed on the computer being managed. The service owns the operating-system integration; the browser is the user-facing control surface.

The design goal is to let an administrator reach the desktop and useful system controls without installing a separate RemotelyDEX client on every device used to connect.

## 2. The two sides of a session

### Access device (browser client)

The access device is where the person opens RemotelyDEX. It can be a phone, tablet, laptop, desktop, or another device with a compatible modern browser. The browser loads the web interface and communicates with the host using authenticated HTTP and WebSocket connections.

The access device does not need to run the same operating system as the host. For example, a phone browser can connect to a Windows host, and a desktop browser can connect to a Linux host, provided that network access and browser capabilities are available.

### Remote host

The remote host is the computer on which RemotelyDEX is installed. It runs the Python service, stores the local account and application database, and uses native operating-system adapters for host information and actions.

Host operating system support is therefore distinct from browser-client compatibility:

| Host OS | Native integration |
|---|---|
| Linux | Linux system adapter, POSIX terminal, systemd-oriented service integration, and x11vnc-based desktop capture for X11 sessions. |
| Windows | Windows system adapter, PowerShell/ConPTY terminal path, Windows service/system integration, and native desktop capture/input implementation. |
| macOS | macOS system adapter, POSIX terminal, launchd integration, and native desktop capture/input implementation. |

A feature can have different requirements on each host. Desktop capture, for example, depends on the host's display server, permissions, and active user session.

## 3. Main capabilities

### Remote desktop
The browser desktop viewer uses noVNC and the RFB protocol. The host controls whether a session is allowed and can enforce view-only or locked states. Connection approval can be required before a session begins. Quality profiles and touch-friendly controls help adapt the interface to different network and screen sizes.

### Integrated desktop workspace
The desktop experience brings the remote computer's working environment into the browser. File browsing belongs inside that desktop workflow; it is not a separate file-sharing service or a standalone Files product.

### Web terminal
The terminal uses xterm.js in the browser and a host-native process/session backend. Linux and macOS use POSIX PTY sessions. Windows uses its supported ConPTY/PowerShell path and fallback behavior. Sessions are tied to authenticated access and are closed when the relevant session is revoked or the host enters lockdown.

### Monitoring and system operations
The host reports CPU, memory, network, disk, and service information. The interface also exposes diagnostics, a performance test, configured shortcuts, and guarded power operations. The exact operations available depend on the host OS and the permissions granted to the service.

### Account and security controls
The application includes first-run owner setup, password authentication, persistent rate limiting, optional TOTP MFA, passkeys/WebAuthn, trusted-device and session controls, login history, optional notifications, desktop view-only/approval controls, and emergency lockdown.

### Optional public relay
The relay is an optional, separately operated component for public access when direct connectivity is not available. It is disabled by default. The relay authenticates host registration and forwards encrypted session data; the browser and host perform the end-to-end cryptographic session work.

## 4. Connection choices

Use the least exposed connection method that meets the requirement:

1. **Trusted LAN:** simplest for devices on the same trusted network.
2. **Private VPN:** recommended for remote access when a private network such as Tailscale is already available.
3. **Direct HTTPS:** suitable when a TLS reverse proxy and network routing are configured correctly.
4. **Self-hosted E2EE relay:** an optional route for networks where inbound host access is not practical, including some CGNAT situations.

Public access is off by default. A public URL is not a substitute for authentication, host approval, secure transport, or key verification.

## 5. First-run lifecycle

1. Install RemotelyDEX on the remote host.
2. Start the host service using the platform installer.
3. Retrieve the one-time setup code printed by the installer.
4. Open the host address from a compatible browser.
5. Create the owner account and sign in.
6. Configure MFA/passkeys and the connection method appropriate to the network.
7. Enable optional relay access only if it is required.

The setup secret is intended for first-run owner creation and is removed after the owner account is created.

## 6. Data and upgrade model

The host keeps its application data locally, separate from the application program files. The database stores account and application state. Upgrade scripts are designed to preserve the existing data directory, back up the application/database before applying an update, and roll back the application if the post-upgrade health check fails.

A fresh installation and an in-place upgrade are different operations. Do not delete the data directory as part of an upgrade. Follow the platform-specific paths and recovery steps in [INSTALL.md](INSTALL.md).

## 7. Security model in brief

- Authentication is required; a reachable URL does not grant access.
- Passwords are hashed with scrypt.
- TOTP secrets are encrypted at rest; passkeys use WebAuthn.
- Sessions, WebSockets, and relay access are revocable.
- Desktop view-only, lock, and optional owner-approval decisions are enforced on the host.
- Sensitive power operations require password confirmation and a short-lived confirmation token.
- Optional relay access uses host identity and end-to-end encryption.
- TLS or a trusted private network is required for safe use beyond a trusted local network.

See [SECURITY-THREAT-MODEL.md](SECURITY-THREAT-MODEL.md) for the detailed threat model and residual risks.

## 8. What the preview is

The public preview is a static, interactive presentation of the user interface. It is useful for exploring layout, navigation, themes, and interaction patterns before installing the software. It is not a hosted RemotelyDEX server and does not connect to a real computer or execute real system actions.

Open the [live preview](https://vaidantkukreja0934.github.io/RemotelyDEX/).

## 9. Current boundaries

- Linux remote desktop capture currently uses x11vnc and requires X11; pure Wayland capture is not supported by this path.
- Windows and macOS native host code is included and passed hosted CI checks, but physical-device validation remains outstanding.
- macOS desktop capture/input requires the relevant privacy permissions.
- Windows secure desktop/UAC surfaces are not available to ordinary user-session capture.
- WebAuthn requires HTTPS or localhost and a correctly configured relying-party origin.
- External network conditions, ISP routing, CGNAT, DNS, TLS termination, and relay availability remain deployment-specific.
