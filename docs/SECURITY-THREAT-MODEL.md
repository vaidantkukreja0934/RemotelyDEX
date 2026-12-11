# RemotelyDEX v1.0.3 — Security Threat Model

## 1. Security posture

RemotelyDEX uses layered authentication, browser-origin protections, session controls and encrypted transport. It does not claim to be perfectly secure or vulnerability-free. Security depends on correct host configuration, safe credentials, patched dependencies and protection of the computer running the service.

## 2. Assets

The application is designed to protect owner credentials and sessions, TOTP secrets and recovery codes, WebAuthn records, host identity keys and E2EE fingerprints, desktop pixels and input, terminal sessions, application database/preferences, and backup files.

## 3. Trust boundaries

1. Browser to host over localhost, trusted LAN, private VPN or HTTPS.
2. Browser to optional relay to host.
3. Host application process to operating-system APIs and subprocesses.
4. Authenticated session to desktop, terminal and sensitive host actions.
5. Installer/release artifacts to the host during installation or upgrade.

The host is a critical trust anchor. A compromised host or browser can expose information after it is decrypted.

## 4. Security controls

| Threat | Relevant v1.0.3 control |
|---|---|
| Unauthorized first-run account creation | One-time setup secret and guarded owner-creation flow |
| Password guessing | Password hashing and login throttling/rate limiting |
| Stolen password | Optional TOTP MFA, recovery codes and WebAuthn passkeys |
| CSRF and cross-site WebSocket abuse | CSRF header, origin validation, cookie protections, CSP and scoped WebSocket tickets |
| Session theft or stale access | Hashed session tokens, idle/absolute expiry, revocation and active-stream cleanup |
| Unauthorized relay host registration | Host challenge/response authentication and pinned host identity |
| Relay interception or host substitution | E2EE key agreement, host identity binding, full-length SHA-256 fingerprint verification and browser-side SAS |
| Replay or message tampering | Authenticated encryption, sequence/replay checks and scoped short-lived tickets |
| Unauthorized desktop input | Host-side view-only and desktop-lock enforcement, plus optional owner approval |
| Sensitive account changes | Step-up authentication for protected operations |
| Sensitive database export | Step-up authentication and restricted temporary backup handling |
| Excessive relay traffic | Bounded relay/host frame handling and per-client limits |
| Accidental power operation | Password verification and short-lived confirmation token |

The release pins the Python cryptography dependency to 48.0.1. Installer payload checksums help detect corruption when the checksum manifest is obtained from the trusted release channel. A checksum is not a publisher signature and does not protect against compromise of the account or release channel.

## 5. E2EE pairing and fingerprint changes

The browser and host establish session keys using the implemented key-agreement and authenticated-encryption flow. The relay forwards encrypted envelopes.

v1.0.3 requires a full 64-hex-character SHA-256 fingerprint for host pin comparison. Older 32-character pins fail closed and must be replaced. Verify a new fingerprint through a separate trusted channel before accepting it. An unexpected change may indicate host-key rotation or an attack; do not accept it automatically.

## 6. Deployment guidance

- Keep the default localhost bind unless you have a deliberate network design.
- Prefer a private VPN or correctly configured HTTPS reverse proxy for remote access.
- Do not expose the application port directly to the public internet.
- Keep Python and operating-system packages patched.
- Protect the runtime data directory, database, backup files and host identity keys.
- Use a unique strong account password and enable MFA.
- Keep recovery codes offline and private.
- Do not share setup secrets, session cookies, pairing secrets or database backups.

## 7. Residual risks and limitations

- Host compromise, malware running as the same user or physical access can undermine local protections.
- A compromised browser/device can access data visible in that session.
- TLS, proxy and host/origin configuration mistakes can weaken transport security.
- Relay availability depends on the separately operated relay and network path.
- Automated CI does not prove every real-world browser, device, display driver or permission flow.
- Physical Windows/macOS desktop validation remains outstanding; see [KNOWN-LIMITATIONS.md](KNOWN-LIMITATIONS.md).

## 8. Vulnerability reporting

Do not publish working exploit details in a public issue. Contact the repository maintainer privately through the repository's available security contact mechanism. Include the affected version, impact and reproduction steps, with secrets removed.
