# RemotelyDEX v1.0.3 — Known Limitations

This page lists current platform and deployment boundaries. It should be read alongside the [testing and validation report](TESTING-AND-VALIDATION.md).

1. **Linux desktop session:** the current Linux remote desktop path uses x11vnc and requires an active X11 desktop session. Pure Wayland capture is not supported by this path.
2. **Physical Windows and macOS validation:** native host implementations passed GitHub-hosted CI checks in prior releases, but full validation on physical Windows and macOS computers has not yet been completed. CI does not reproduce every hardware, driver, display, permission, or user-session condition.
3. **Real host operations:** actual reboot/poweroff, privilege configuration, and service-management behavior depend on the host's permissions and configuration. CI uses guarded or dry-run paths for sensitive actions.
4. **Desktop permissions:** macOS requires Screen Recording and Accessibility permissions for the corresponding desktop features. Windows secure desktop/UAC surfaces are outside normal user-session capture.
5. **Browser capabilities:** use a current browser with JavaScript modules, WebSockets, and Web Crypto support. WebAuthn/passkeys require HTTPS or localhost and a correctly configured relying-party ID/origin.
6. **TLS termination:** RemotelyDEX does not provide its own general-purpose public TLS termination. Use a private VPN or a correctly configured TLS reverse proxy when connecting across untrusted networks.
7. **Public network reachability:** direct access, dynamic DNS, router port forwarding, and relay availability depend on the ISP, firewall, NAT/CGNAT, DNS, and external infrastructure. Public access is disabled by default.
8. **Relay deployment:** the optional relay is a separately operated service. Its availability and performance depend on the server and network where it is deployed.
9. **Preview scope:** the GitHub Pages preview is a static interactive UI demonstration. It does not connect to a live host and does not execute real remote desktop, terminal, or system operations.
10. **Performance:** real-world desktop frame rate, bandwidth, latency, and resource use vary by host hardware, desktop environment, browser, and network. Historical measurements are not universal guarantees.
