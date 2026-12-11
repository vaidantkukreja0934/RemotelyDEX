# RemotelyDEX v1.0.4 — Security Threat Model

## 1. Security Posture & Honest Boundaries
RemotelyDEX does not claim "perfect security" or "zero vulnerabilities", and uses only established cryptographic primitives (`cryptography`, WebCrypto `crypto.subtle`, `hashlib.scrypt`, `hmac`, `secrets`).

## 2. Assets & Trust Boundaries
- **Protected Assets**: Host desktop session (X11), PTY shell sessions, user credentials, encrypted TOTP secrets (`totp_master.key`), WebAuthn public keys, Ed25519/ECDSA P-256 host identity keys (`0600`), SQLite database (`0700` dir).
- **Trust Boundaries**:
  1. Browser <-> Host (Direct LAN / Tailscale VPN / Direct HTTPS)
  2. Browser <-> Authenticated Zero-Trust Relay <-> Host (Public Access Relay mode)
  3. Host process <-> Local OS (`x11vnc` bound to `127.0.0.1`, `sudo -n systemctl` for power)

## 3. Threats & Mitigations
| Threat | Mitigation |
|---|---|
| Unauthorized first-run takeover | Atomic `O_EXCL` `0600` `setup-secret` file, deleted immediately upon admin creation; `BEGIN IMMEDIATE` transaction lock. |
| Brute-force / credential stuffing | `scrypt` (`N=32768, r=8, p=1`), constant-time `DUMMY_PW` check, SQLite-persisted per-IP and per-username rate limits surviving restarts. |
| Stolen password | Optional RFC 6238 TOTP MFA (encrypted at rest via `totp_master.key`, fail-closed on key corruption), ±1 step tolerance, replay prevention (`totp_last_step`), 8 hashed one-time backup codes, plus Passkeys (WebAuthn ES256/Ed25519/RS256) with strict `RP_ID`/`Origin` validation. |
| Unauthorized MFA replacement/disable | `/api/mfa/setup` replacement and `/api/mfa/disable` mandate both account password and a valid current TOTP or backup code. |
| CSRF & Cross-Site WebSocket Hijacking | `X-RDX: 1` header, `SameSite=Strict` HttpOnly cookies, strict `Origin` validation on HTTP mutating routes and WebSockets, single-use WS tickets, dynamic CSP `connect-src`. |
| Session hijacking / fixation | Tokens stored only as SHA-256 hashes; `session_epoch` incremented on rotation/lockdown; active WebSockets & relay clients disconnected on revocation. |
| Unauthorized relay host registration / hijacking | `relay_server.py` enforces Ed25519 challenge-response (`auth_challenge` / `auth_response`) with 32-byte random nonce, timestamp check, and durable atomic pinned keys (fails closed if storage is corrupted). |
| Relay MitM / unpinned first-time pairing | `e2ee.js` requires `#fp=`/`#ecfp=` out-of-band pinning or an existing localStorage pin (rejects unpinned first-time relay pairing), verifies Ed25519 `ecdsa_bind_sig`, and computes SAS locally from the ECDH shared secret. |
| Unauthorized desktop input / access | Host-side `RfbClientFilter` drops `KeyEvent`, `PointerEvent`, and `ClientCutText` when `view_only` or `locked`; optional server-side connection approval gate (`/api/desktop/approvals`). |
| Accidental privilege escalation | Power actions require current password + single-use 120s confirmation token; `x11vnc` binds `-localhost` only; app shortcuts validate executable names. |

## 4. Residual Risks
- Direct HTTP without TLS (outside Tailscale) exposes cookies/traffic on the local wire; always use Tailscale or a TLS reverse proxy (Caddy/Nginx) beyond trusted LANs.
- Host compromise (root access on the host) compromises all local keys and sessions.
- Physical hardware & X11 display testing remains owner-side until verified on the target Linux host.

## Single-Worker Deployment, SQLite WAL & Transport Boundaries (v1.0.4)

- **Single-Worker Process Model:** RemotelyDEX enforces `workers=1` in `uvicorn.run(...)` because WebSocket tickets (`WS_TICKETS`), desktop viewer tracking (`DESK.viewers`), and active terminal PTYs (`TERMS`) reside in process memory. Multi-worker deployment is not supported.
- **SQLite WAL & `synchronous=NORMAL`:** `db.py` uses `PRAGMA journal_mode=WAL` with `PRAGMA synchronous=NORMAL` to reduce fsync overhead on low-power disks. This is crash-safe against process/application crashes; in a sudden OS power-loss event, the last committed WAL transaction could roll back while preserving database structural integrity (`PRAGMA integrity_check` runs on upgrader rollback).
- **E2EE vs. Direct/Tailscale Transport:** End-to-end encryption (X25519 + Ed25519 host pinning + AES-256-GCM) protects the Public Access Relay tunnel so the relay server cannot inspect desktop/auth traffic. Direct LAN/Tailscale sessions rely on Tailscale WireGuard or reverse-proxy TLS plus application-layer authentication, CSRF checks, and single-use scoped WebSocket tickets.
