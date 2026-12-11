# RemotelyDEX v1.0.3 — Feature and Verification Matrix

This matrix distinguishes implemented product areas from the evidence available for them. Automated tests do not certify every physical device or deployment. See [TESTING-AND-VALIDATION.md](TESTING-AND-VALIDATION.md) and [KNOWN-LIMITATIONS.md](KNOWN-LIMITATIONS.md).

| Feature area | v1.0.3 status | Verification evidence | Boundary |
|---|---|---|---|
| First-run owner setup | Implemented | API/security and regression tests | Setup secret is for initial owner creation |
| Password authentication and rate limiting | Implemented | API/security tests | Protect credentials and keep host patched |
| TOTP MFA and recovery codes | Implemented | API/security tests | Keep recovery codes private |
| Passkeys / WebAuthn | Implemented | WebAuthn/API tests | Requires HTTPS or localhost and matching RP configuration |
| Browser sessions and revocation | Implemented | Session and regression tests | Idle and absolute expiry apply |
| E2EE session establishment | Implemented | Cryptographic and relay tests | Full SHA-256 fingerprint re-pinning may be required |
| Optional authenticated relay | Implemented | Relay integration and hardening tests | Optional; disabled by default |
| Desktop approval and host-side controls | Implemented | API/regression tests | View-only and desktop lock are enforced by the host |
| Linux remote desktop | Implemented | Linux tests and integration checks | Requires active X11 and x11vnc |
| Windows/macOS native desktop paths | Included | Hosted cross-platform CI | Physical-device capture/input testing outstanding |
| Browser terminal | Implemented | API/WebSocket and platform tests | Uses platform-specific terminal facilities |
| Monitoring and diagnostics | Implemented | API/integration tests | Sampling adapts to demand; readings depend on OS APIs |
| Power controls | Implemented | Guarded API and dry-run/integration tests | Real actions depend on host permissions/configuration |
| Desktop workspace file browsing | Part of Desktop experience | Product/UI implementation | Not a separate Files app or file-sharing service |
| Wallpaper and avatar handling | Implemented | API/regression tests | Upload types and size limits are enforced |
| Fresh installation | Implemented | Platform installer checks | Review platform prerequisites |
| In-place upgrade and rollback | Implemented | Installer/upgrade test paths and CI | Keep an independent backup |
| PWA and responsive interface | Implemented | Asset, syntax and UI checks | Mobile browser behaviour still needs device testing |

## Release verification summary

The reported v1.0.3 [GitHub Actions run 48802580966](https://github.com/vaidantkukreja0934/RemotelyDEX/actions/runs/48802580966) completed successfully on Ubuntu, Windows and macOS hosted runners. The Linux development run reported 11 suites and 299/299 checks passing.

These results support the tested code paths only. They do not certify physical Windows/macOS desktop capture, every browser/PWA interaction, every network topology or every real power-management configuration.
