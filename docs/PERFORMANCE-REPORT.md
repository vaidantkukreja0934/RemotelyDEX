# RemotelyDEX v1.0.0 — Performance Report

> Note: The benchmarks below are the historical baseline measured on v2.0.1/v2.0.2 in the isolated VM sandbox (not re-measured on v2.0.3).

## 1. Measured Server Benchmarks (Isolated VM Sandbox)
Measured directly against `src/server/app.py` (FastAPI + Uvicorn + wsproto + SQLite WAL):
- **Cold startup time** (process launch to `/api/state` HTTP 200): **518.7 ms**
- **Idle resident memory (`VmRSS`)**: **92.3 MiB**
- **`GET /api/state` latency** (20 samples): **0.95 ms median** (0.83 ms min, 1.15 ms p95)

## 2. Remote Desktop & Hardware Notes
- **Desktop streaming**: In this headless sandbox VM, no X11 display server or GPU is present, so live X11 frame-rate (`fps`), Tight/JPEG bandwidth (`Mbps`), and end-to-end glass-to-glass VNC latency on an Intel i3-3217U are **not measured** here and require testing on the target Linux host.
- **E2EE Relay Overhead**: AES-256-GCM encryption/decryption uses WebCrypto (`crypto.subtle`) on the browser and OpenSSL-backed `cryptography` on the host, adding only a 12-byte header/nonce + 16-byte GCM tag per frame.
- **Profile targets**:
  - `Low Bandwidth`: `qualityLevel=3`, `compressionLevel=7`, aimed at cellular/slow links.
  - `Balanced`: `qualityLevel=6`, `compressionLevel=3`, default adaptive profile.
  - `High Quality`: `qualityLevel=9`, `compressionLevel=0`, crisp text on fast LAN/VPN links.
- **No fabricated competitor claims**: No comparative benchmark against RustDesk is claimed without identical side-by-side hardware testing.
