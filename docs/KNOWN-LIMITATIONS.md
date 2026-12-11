# RemotelyDEX v1.0.4 — Known Limitations & Requirements

1. **Linux X11 Requirement:** Remote Desktop capture on Linux uses `x11vnc` and requires an active X11 desktop session (standard on Linux Mint Cinnamon, XFCE, and X11 GNOME/KDE). Pure Wayland sessions are not captured.
2. **Windows & macOS Native Host Permissions:**
   - **macOS:** Requires **Screen Recording** and **Accessibility** permissions for the Python/service host in System Settings to capture pixels and inject input events.
   - **Windows:** Standard user-session GDI capture cannot read elevated UAC/secure-desktop prompts; run the service with appropriate session privileges if needed.
3. **Passkeys (WebAuthn) Context:** Browsers require HTTPS (or `localhost`) and a matching `RP_ID` (`RDX_RP_ID` / `RDX_RP_ORIGIN` or `RDX_ALLOWED_HOSTS`) for Passkey registration and sign-in.
4. **TLS Termination:** RemotelyDEX serves HTTP/WS locally on `127.0.0.1:8770`. Use **Tailscale HTTPS**, a TLS reverse proxy (Caddy/Nginx), or the **E2EE Relay** when accessing over untrusted networks.
5. **Public Access & CGNAT:** Direct port-forwarded HTTPS requires a reachable public IPv4/IPv6 address. Networks behind carrier-grade NAT (CGNAT) should use **Tailscale** or **E2EE Relay** mode.
6. **Relay Rate Limiting:** `relay_server.py` enforces per-IP ticket rate limits and short-lived single-use pairing tickets to protect against brute-force or replay attempts.
