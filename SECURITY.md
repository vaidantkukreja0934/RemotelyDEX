# Security Policy

## Reporting a vulnerability

Please do **not** open a public issue for security vulnerabilities. Report privately to the repository owner via GitHub (use **Security → Report a vulnerability** on this repository if available, or contact the owner privately on GitHub).

Include what you found, how to reproduce it, and the impact you expect. Please give the maintainer a reasonable chance to fix the issue before disclosing it publicly.

## Scope notes

- RemotelyDEX is designed for private-network (Tailscale/LAN) access; the optional relay is end-to-end encrypted and disabled by default.
- Always change any default/example values, keep the host updated, and only expose the service through a trusted private network, a TLS reverse proxy, or the authenticated E2EE relay.
- See [docs/SECURITY-THREAT-MODEL.md](docs/SECURITY-THREAT-MODEL.md) for the threat model.
