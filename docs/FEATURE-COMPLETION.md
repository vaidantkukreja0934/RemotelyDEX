# RemotelyDEX Feature Matrix

This matrix summarizes implemented product areas. Exact availability depends on host OS, desktop session, browser, permissions, and release version. The `main` branch may include changes not present in the published v1.0.4 release.

| Category | Feature | Implementation / scope |
|---|---|---|
| Authentication | First-run setup | One-time setup secret and owner account creation |
| Authentication | Password security | Scrypt password hashing and rate limiting |
| Authentication | TOTP MFA | RFC 6238 TOTP with replay protection and one-time recovery codes |
| Authentication | Passkeys / WebAuthn | Browser-based WebAuthn credentials with RP ID and Origin validation |
| Authentication | Sessions | Session rotation/revocation, trusted devices, and login history |
| Relay | Encrypted relay | Optional standalone relay with host identity checks, pairing tickets, and encrypted session envelopes |
| Networking | Private VPN | Read-only Tailscale/WireGuard status detection; VPN configuration remains outside RemotelyDEX |
| Remote Desktop | Host capture/input | Linux X11 via x11vnc; native Windows/macOS adapters subject to session and OS permissions |
| Remote Desktop | Access controls | View-only/lock filtering and optional owner approval |
| Terminal | Multi-tab terminal | Authenticated WebSocket terminal sessions using platform-specific shells/PTY support |
| Monitoring | System telemetry | CPU, memory, storage, network, service visibility, and diagnostics |
| Computer controls | Quick actions | Supported lock/mute and guarded sleep/restart/shutdown actions |
| Desktop experience | Desktop workspace | Desktop-oriented interaction, including Nemo integration within the Desktop experience |
| PWA and theming | Browser experience | Responsive UI, themes, accent customization, and supported PWA installation |
| Deployment | Host installers | Linux, Windows, and macOS installer/upgrade scripts |
| Deployment | Recovery | Platform-specific backup/rollback mechanisms and owner recovery utility |

## Explicit product scope

Nemo integration is part of the Desktop experience. There is **no separate standalone Files/file-sharing feature** in the current product scope. Do not treat standalone Files UI, APIs, or a separate file manager as implemented or as a missing feature.
