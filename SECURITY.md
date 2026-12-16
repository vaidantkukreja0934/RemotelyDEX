# Security Policy

## Supported version

Security fixes are developed against the current `main` branch. The latest published release may not contain every fix that has since reached `main`; check the [release history](https://github.com/vaidantkukreja0934/RemotelyDEX/releases) when assessing a deployment.

## Reporting a vulnerability

Please do not publish an exploitable vulnerability in a public issue.

Use GitHub's **Report a vulnerability** action on the repository's Security tab when private vulnerability reporting is enabled. If that option is unavailable, contact the repository maintainer privately through the contact method listed on the maintainer's GitHub profile.

Include:
- Affected version or commit.
- Host operating system and deployment method.
- Clear reproduction steps and impact.
- Relevant logs with passwords, setup secrets, session cookies, tokens, private keys, and personal data removed.

Please allow time for investigation and a coordinated fix before public disclosure.

## Deployment guidance

- Keep RemotelyDEX behind a trusted private network or TLS-terminating reverse proxy when accessed remotely.
- The optional relay is disabled by default; configure it deliberately and follow the [security threat model](docs/SECURITY-THREAT-MODEL.md).
- Use a strong unique account password and enable MFA where appropriate.
- Keep the host OS, Python runtime, and dependencies updated.
- Protect the RemotelyDEX data directory and backups as sensitive information.
- Do not share first-run setup codes, recovery codes, relay pinning material, or session data.

See [docs/SECURITY-THREAT-MODEL.md](docs/SECURITY-THREAT-MODEL.md) for documented trust boundaries, mitigations, and residual risks.
