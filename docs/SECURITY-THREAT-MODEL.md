# RemotelyDEX Security Threat Model

## 1. Security posture

RemotelyDEX is self-hosted software that can expose powerful computer-control capabilities. No deployment is perfectly secure. The owner is responsible for securing the host operating system, network path, backups, and credentials.

## 2. Protected assets

- Owner credentials, session tokens, MFA secrets, recovery codes, and WebAuthn credential records.
- Host identity and relay-pinning keys.
- SQLite database and its WAL/SHM sidecar files.
- Desktop input/output and active terminal sessions.
- Host configuration, service permissions, and power-control capabilities.

Treat the entire data directory and its backups as sensitive.

## 3. Trust boundaries

1. Browser to host over LAN, private VPN, or TLS reverse proxy.
2. Browser to optional encrypted relay to host.
3. RemotelyDEX process to local operating system services and desktop session.
4. Application process to local SQLite database and key material.

## 4. Implemented protections

| Threat | Protection documented in the implementation |
|---|---|
| Unauthorized first-run owner creation | One-time setup secret, exclusive file creation, restrictive permissions where supported, and removal after owner creation |
| Password guessing | Scrypt password hashing, constant-time verification paths, and persisted rate limiting |
| Stolen password | Optional TOTP MFA, one-time recovery codes, and WebAuthn/passkeys where supported by browser origin and RP configuration |
| Session theft or reuse | HttpOnly/SameSite cookies, hashed session-token storage, session rotation/revocation, and single-use WebSocket tickets |
| Cross-site requests | Required application request header, Origin checks, security headers, and Content Security Policy |
| Relay host impersonation | Host identity challenge/response and pinned identity material |
| Relay traffic inspection | Optional relay uses ECDH P-256 key agreement, HKDF-SHA256, and AES-256-GCM protected session envelopes; host identity binding/pinning is part of the handshake |
| Unauthorized desktop input | Host-side filtering for view-only/locked sessions and optional connection approval |
| Unintended power actions | Password verification and short-lived, single-use confirmation tokens |

These are implementation descriptions, not a guarantee that every deployment is correctly configured or immune to attack. Review the source and current release before relying on any control.

## 5. Transport boundaries

- The optional relay is disabled by default.
- Direct LAN or Tailscale traffic relies on the security properties of that network path plus RemotelyDEX authentication and session controls.
- When using an untrusted network, use Tailscale or a correctly configured TLS reverse proxy. Do not expose the local plain-HTTP listener directly to the public internet.
- The encrypted relay protects the relay-mediated session payload; it does not protect a compromised host, browser, or endpoint.

## 6. Residual risks and operational guidance

- A compromised host account or administrator can access local application data and active sessions.
- A compromised browser/device can observe screen contents, keystrokes, and credentials after sign-in.
- Backups contain sensitive database and key material; encrypt and restrict access to them.
- Incorrect reverse-proxy Host/Origin/RP configuration can break WebAuthn or weaken deployment assumptions.
- Linux remote desktop capture currently requires X11; Wayland-only environments are not supported for capture.
- OS permissions and session isolation affect Windows and macOS capture/input behavior.
- SQLite WAL mode and normal synchronous settings balance performance and durability; keep backups and avoid power-loss assumptions.

## 7. Deployment checklist

- Use a strong, unique owner password.
- Enable MFA where appropriate and store recovery codes securely.
- Keep the host OS and Python dependencies updated.
- Restrict access to the host port using a private network or trusted reverse proxy.
- Keep the relay disabled unless it is intentionally configured.
- Protect the data directory and backups.
- Never share setup secrets, recovery codes, session cookies, private keys, or unredacted diagnostic bundles.

See [SECURITY.md](../SECURITY.md) for vulnerability reporting.
