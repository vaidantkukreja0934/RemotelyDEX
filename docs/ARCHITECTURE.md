# RemotelyDEX v1.0.4 — Architecture Report

## 1. High-Level Architecture
RemotelyDEX v1.0.4 is a modular, lightweight, browser-first remote computer access platform:

- **Backend (`src/server/`)**: Modular **FastAPI + Uvicorn (wsproto)** Python application (`config.py`, `db.py`, `security.py`, `webauthn.py`, `e2ee.py`, `monitor.py`, `desktop.py`, `terminal.py`, `public_access.py`, `relay_client.py`, `main.py`).
- **Database**: Embedded **SQLite** in WAL mode (`remotelydex.db`, `0700` data dir) with additive schema migrations preserving v1 tables (`users`, `sess`, `events`).
- **Frontend (`src/web/`)**: Zero-build-step ES module SPA (`index.html`, `app.js`, `app.css`, `e2ee.js`, `wall.js`) with vendored **noVNC** and **xterm.js**, plus canonical dark/light SVG & PNG PWA branding.
- **Authenticated Zero-Trust Relay (`src/relay/relay_server.py`)**: Standalone WebSocket relay + public access portal (`GET /r/{host_id}`, `POST /r/{host_id}/ticket`, `WS /relay/host/{host_id}`, `WS /relay/client/{host_id}`) pairing outbound host tunnels and browser clients by `host_id`, forwarding only opaque E2EE envelopes.

## 2. Two Independent Connection Methods
1. **Private VPN Access (Unchanged)**: Tailscale / WireGuard / LAN access works independently. `monitor.py` performs read-only interface detection (`tailscale0`, `wg*`, `tun*`) and never modifies VPN configuration.
2. **Optional Public Access (OFF by Default)**:
   - Disabled by default (`public_access.enabled = 0`).
   - Network & CGNAT diagnostics (`public_access.py`) inspect local IPv4, public IPv4/IPv6, RFC 6598 (`100.64.0.0/10`) CGNAT, and incoming port reachability.
   - **Direct-first, Relay-fallback**: Prefers Direct HTTPS (with optional DuckDNS/Dynu/FreeDNS DDNS + reverse proxy) when reachable; falls back to the **E2EE Relay** when behind CGNAT or closed router NAT.
   - **Public Relay Portal & Ticket Flow**: Opening `/r/{host_id}` serves the RemotelyDEX relay portal (`e2ee.js` + `app.js`). Submitting valid credentials (`username`, `password`, optional `totp_code`) to `POST /r/{host_id}/ticket` issues a short-lived, single-use, `host_id`-scoped pairing ticket used to open `WS /relay/client/{host_id}`.
   - A public URL alone never grants access: full authentication is enforced both at ticket issuance and inside the host-side E2EE session (`auth` envelope verified against the host's SQLite user DB).

## 3. End-to-End Encrypted Relay Data Path
```
Browser (noVNC RFB)
  <-> e2ee.js (WebSocket-compatible E2EE adapter: ECDH P-256 + HKDF-SHA256 + AES-256-GCM)
  <-> Relay (src/relay/relay_server.py: opaque frame forwarding, host/ticket auth, cross-host isolation)
  <-> Host RelayClient (src/server/relay_client.py: Ed25519 challenge-response auth + E2EE session)
  <-> Host Desktop / x11vnc (127.0.0.1:5900, RFB bytes decrypted only on host)
```
- `relay_client.py` maintains an outbound tunnel to `/relay/host/{host_id}` whenever Public Access Relay mode is active (`public_access.enabled` + `relay_url`), surviving host/relay disconnects with automatic exponential backoff reconnect.
- Each browser client establishes an independent `E2EESession` identified by `client_id` and bound to the Ed25519 host signature over `(host_id, client_id, host_eph_pub, client_eph_pub)`.
- After key confirmation, the browser sends an encrypted `auth` message inside the E2EE channel; the host verifies username, password (`scrypt`), and TOTP before bridging the E2EE tunnel to local `x11vnc` (`127.0.0.1`).

## 4. Remote Desktop Transport Evaluation
- **Baseline**: `x11vnc` -> local TCP -> FastAPI WebSocket (`/ws/vnc/desktop`) or E2EE Relay Tunnel -> browser **noVNC** (`RFB`).
- **Why retained over full WebRTC replacement**: On modest X11 hardware (Intel i3-3217U, no dedicated GPU), `x11vnc` + Tight/JPEG encoding provides crisp text, deterministic memory usage, and zero video-encoder CPU spikes, whereas software H.264/VP8 encoding via `aiortc` + `libx264`/`libvpx` consumes significantly more CPU for static desktop text.
- **Enhancements added**: Quality profiles (`low`, `balanced`, `high`), `xrandr` multi-monitor geometry query, Direct vs. Touchpad touch mode, pinch-zoom & pan, bidirectional clipboard sync, virtual modifier bar, mobile soft keyboard bridge, and `webrtc_available()` capability detection for future optional media tracks.
