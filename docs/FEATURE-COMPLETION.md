# RemotelyDEX v1.0.2 — Feature Completion & Verification Matrix

This matrix describes implemented feature areas and the level of automated verification recorded for v1.0.2. Passing automated checks does not imply physical-device certification; see [TESTING-AND-VALIDATION.md](TESTING-AND-VALIDATION.md).

| Feature | Implementation status | Verification | Notes |
|---|---|---|---|
| First-run owner setup and setup-secret gating | Implemented | API/integration tests | One-time secret is removed after owner creation. |
| Password authentication and rate limiting | Implemented | API/security and regression tests | scrypt password hashing, persistent rate limiting, CSRF and origin protections. |
| TOTP MFA and recovery codes | Implemented | API/security tests | TOTP secrets encrypted at rest; replay protection and recovery-code checks. |
| Passkeys / WebAuthn | Implemented | Unit/API tests | Full browser ceremony requires HTTPS or localhost and correct relying-party configuration. |
| Sessions and trusted devices | Implemented | API/security and regression tests | Session rotation/revocation and active WebSocket closure are covered by tests. |
| Authenticated E2EE | Implemented | Unit/integration tests | Ed25519 host identity, ECDH P-256, HKDF-SHA256, AES-256-GCM, key pinning and browser-side SAS. |
| Authenticated relay | Implemented | Relay integration tests | Host authentication, scoped single-use tickets, encrypted session transport, and relay isolation. |
| Host-enforced desktop authorization | Implemented | API/regression tests | View-only, desktop lock, and optional owner approval are enforced by the host. |
| Linux desktop viewer | Implemented | API/integration checks | x11vnc + noVNC/RFB; requires an active X11 session. |
| Windows/macOS native desktop paths | Implemented | Cross-platform CI checks | Physical-device capture/input validation remains outstanding. |
| Browser terminal | Implemented | API/WebSocket and cross-platform tests | POSIX PTY on Linux/macOS; supported ConPTY/PowerShell path on Windows. |
| Monitoring and diagnostics | Implemented | API/integration tests | CPU, memory, network, disk, service information, health, diagnostics, and performance endpoint. |
| Power controls and app shortcuts | Implemented | Dry-run/integration tests | Real host power actions require appropriate host-side permission configuration. |
| Integrated desktop file browsing | Part of desktop workspace | UI/product behavior | File browsing belongs inside the desktop experience; it is not a separate standalone Files service. |
| Fresh installers and in-place upgraders | Implemented | Platform CI validation | Platform-specific installers; upgrade backup and rollback paths are tested. |
| Branding and PWA assets | Implemented | Automated asset tests | SVG/PNG assets and browser-installable app metadata. |
