# RemotelyDEX v1.0.4 — Performance & Efficiency Guide

## ⚡ Runtime Characteristics

- **Lightweight Backend:** Built on FastAPI + Uvicorn + `wsproto` with SQLite WAL storage and demand-driven system sampling (`SAMP.mark_demand()`), keeping idle CPU and memory footprint minimal when no dashboard is open.
- **Non-Destructive Live UI Updates:** Overview and Monitoring dashboards poll `/api/ping` and `/api/system` in parallel and patch changed metrics, SVG polylines, donut arcs, and process rows in place—eliminating full-DOM teardowns and glass re-compositing jank on mobile and tablet browsers.
- **Instant Quick Actions:** `Mute/Unmute` invalidates the audio TTL cache immediately on toggle so UI controls and state stay synchronized without waiting for the next polling cycle.
- **Native RFB Pixel Pipeline:** Vectorized 32-bpp BGRA-to-RGBA conversion processes 1920×1080 frames in under 5 ms median on standard x86_64 Python 3.11 environments.

## 🎛️ Remote Desktop Quality Profiles

| Profile | `qualityLevel` | `compressionLevel` | Best For |
|---|---|---|---|
| **Low** | `3` | `7` | Cellular connections and constrained links |
| **Balanced** *(Default)* | `6` | `3` | Everyday Tailscale, Wi-Fi, and E2EE Relay use |
| **High** | `9` | `0` | Crisp text and UI work on fast LAN / fiber links |

## 🔐 E2EE Relay Overhead

- End-to-end encryption uses hardware-accelerated **AES-256-GCM** (WebCrypto `crypto.subtle` in the browser and OpenSSL-backed `cryptography` on the host), adding only a 12-byte nonce/header and 16-byte authentication tag per frame.
