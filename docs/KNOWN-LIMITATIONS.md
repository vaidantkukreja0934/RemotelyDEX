# RemotelyDEX v1.0.3 — Known Limitations

Read this page with the [testing and validation report](TESTING-AND-VALIDATION.md).

## Platform

1. **Linux desktop:** the current remote desktop path uses x11vnc and requires an active X11 desktop session. Pure Wayland capture is not supported by this path.
2. **Windows/macOS hardware validation:** native host implementations passed the reported GitHub-hosted CI jobs, but physical Windows and macOS desktop capture/input testing has not been completed. CI cannot reproduce every driver, permission, hardware or user-session condition.
3. **macOS permissions:** Screen Recording and Accessibility permissions are required for corresponding desktop capture/input features.
4. **Windows secure desktop:** secure desktop/UAC surfaces are outside normal user-session capture.
5. **Terminal behaviour:** shell availability and process management vary by operating system and host configuration.

## Browser and authentication

6. Use a current browser with JavaScript modules, WebSockets and Web Crypto support.
7. WebAuthn/passkeys require HTTPS (or localhost) and correctly configured relying-party ID and origin. Authenticator capabilities vary.
8. Mobile browser/PWA behaviour can differ for touch, virtual keyboards, clipboard, screen locking and background execution; physical-device testing remains necessary.

## Network and deployment

9. The service defaults to localhost. Remote access requires a deliberate private-network or HTTPS reverse-proxy configuration.
10. RemotelyDEX does not provide general-purpose public TLS termination. Use a private VPN or correctly configured TLS reverse proxy across untrusted networks.
11. Direct reachability and relay availability depend on firewall, ISP, NAT/CGNAT, DNS and external infrastructure.
12. The optional relay is separately operated and disabled by default. Its uptime, capacity and latency depend on its deployment.
13. The GitHub Pages preview is a static demonstration; it does not connect to a live host or perform actual desktop, terminal or system operations.

## Upgrade and security

14. v1.0.3 requires the full 64-hex SHA-256 host fingerprint. Existing 32-character pins fail closed and may need re-pinning after verification through a trusted separate channel.
15. Upgrade/rollback scripts can only protect against failures they can detect and handle. Keep an independent backup before upgrading.
16. Host compromise, malicious software running with the same user privileges or physical access to an unlocked host can undermine application-level protections.

## Performance

17. Frame rate, bandwidth, latency, CPU, memory and battery use vary with hardware, resolution, browser, viewer count and network. No universal performance guarantee is made.
18. Automated coverage of native RFB and platform adapters does not replace real-world interoperability and long-duration testing.
