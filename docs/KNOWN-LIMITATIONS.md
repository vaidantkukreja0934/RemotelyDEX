# RemotelyDEX — Known Limitations & Requirements

These limitations describe the current project implementation and may change in later releases.

1. **Linux desktop capture:** Linux remote desktop capture requires an active X11 desktop session and `x11vnc`. Pure Wayland sessions are not currently captured.
2. **Windows desktop session:** Native capture/input requires an interactive user desktop. The service cannot capture secure desktop/UAC prompts as ordinary desktop content.
3. **macOS permissions:** Screen Recording and Accessibility permissions must be granted to the host process for desktop capture and input. macOS privacy controls may require restarting the application after permissions change.
4. **Passkeys/WebAuthn:** Browsers require a secure context (HTTPS or localhost) and a matching RP ID/Origin configuration. Reverse-proxy and Tailscale hostnames must be configured consistently.
5. **TLS:** The local application listener uses HTTP/WebSocket on loopback by default. For access over untrusted networks, use Tailscale or a trusted TLS reverse proxy. Do not expose the local plain-HTTP listener directly to the internet.
6. **Public access:** Public access is disabled by default. Direct access requires reachable public networking and TLS termination; networks behind CGNAT should use a private VPN or intentionally configured encrypted relay.
7. **Relay deployment:** The optional relay is a separate service and requires its own public URL, TLS termination, and allowed-origin configuration. It is not needed for LAN/private VPN use.
8. **Single worker:** The server's in-memory WebSocket, desktop viewer, and terminal state assumes one application worker. Multi-worker deployments are unsupported.
9. **Host-specific features:** Monitoring details, service controls, desktop capture, and terminal behavior vary by OS and permissions.
10. **Standalone Files feature:** The product does not include a separate standalone Files/file-sharing interface or Files API. Nemo integration is part of the Desktop experience only.

See [Installation and recovery](INSTALL.md) and the [Security threat model](SECURITY-THREAT-MODEL.md) before exposing a host to remote networks.
