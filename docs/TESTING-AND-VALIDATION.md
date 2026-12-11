# RemotelyDEX v1.0.3 — Testing and Validation

## 1. Purpose

This document records the available v1.0.3 automated verification and explains what it does and does not demonstrate. Hosted CI, local tests, simulated integration tests and physical-device testing are different kinds of evidence.

## 2. Recorded release verification

### GitHub Actions

The reported v1.0.3 workflow run completed successfully on all three hosted runner platforms:

- [GitHub Actions run 48802580966](https://github.com/vaidantkukreja0934/RemotelyDEX/actions/runs/48802580966)

| Runner | Workflow result |
|---|---|
| Ubuntu | Success |
| Windows | Success |
| macOS | Success |

### Linux development test run

The release implementation report records 11 suites and 299/299 checks passing on Linux with Python 3.12. This is a reported local development result, not a per-platform CI assertion count.

The exact test set can evolve. Use the current repository tests and workflow as the executable source of truth rather than copying a stale assertion total into unrelated documents.

## 3. Coverage areas

The v1.0.3 suite includes coverage for API/authentication/owner setup/MFA/session behaviour; security regressions and protected actions; E2EE and host identity; relay ticketing and message handling; desktop/RFB protocol handling; terminal validation and lifecycle; monitoring and platform adapters; installer, upgrade, data preservation and rollback; frontend syntax and static assets; branding and release consistency.

The exact test files and platform-specific skips are defined in the repository's CI workflow. A skipped platform-inapplicable assertion is not evidence that the skipped behaviour was tested.

## 4. What passing hosted CI supports

A successful workflow supports the claim that configured automated checks completed on the named GitHub-hosted operating-system runners at the tested commit. Depending on the job, this includes Python tests, platform-specific installer checks, JavaScript syntax checks and shell/PowerShell validation.

The release report also records an isolated Linux upgrade test covering account/database preservation and rollback after a failed health check. This is sandbox evidence; it does not guarantee every user's filesystem, permissions or disk state.

## 5. What CI does not prove

Hosted CI is not the same as testing on actual computers. It does not prove:

- Physical Windows desktop capture/input across hardware, graphics drivers and user sessions.
- Physical macOS capture/input across hardware and permission states.
- Every Linux desktop configuration; the current Linux desktop path requires X11 and x11vnc.
- Every browser, tablet, mobile PWA, touch or virtual-keyboard combination.
- Real-world frame rate, latency, bandwidth, battery use or long-duration memory behaviour on all hardware.
- Reachability through every ISP, firewall, router, NAT or CGNAT setup.
- Correct real reboot/shutdown behaviour on every host.
- Successful passkey registration with every authenticator.

Physical Windows and macOS validation remains outstanding. Real Linux desktop and mobile-browser testing should also be performed on intended devices before relying on the application for critical administration.

## 6. Re-running tests

Create an isolated environment and install the development requirements:

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
~~~

Run the Python test files using the project's supported test invocation. CI may set platform-specific environment variables and run additional installer checks, so a generic local invocation is not necessarily identical to the full matrix.

For the authoritative platform result, consult the linked Actions run and confirm that it corresponds to the release commit.

## 7. Test data and safety

Tests should use temporary directories, synthetic accounts, generated keys, mock services and disposable databases. Never reuse CI setup secrets or test credentials for a real account.

Do not point installer/upgrade tests at a live RemotelyDEX data directory. Do not run destructive recovery tests against a production installation.

## 8. Reporting results

A useful test report includes the commit SHA and ref, operating system and Python version, exact command/workflow run, passed/failed/skipped counts where available, platform exclusions, and whether tests used mocks, a sandbox, hosted CI or physical hardware.

Do not describe a test as passed if it was skipped, did not execute or only checked that a file exists.
