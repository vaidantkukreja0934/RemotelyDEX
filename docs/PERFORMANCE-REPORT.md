# RemotelyDEX Performance & Efficiency Guide

Performance depends on host CPU, memory, display resolution, desktop compositor, encoding settings, network latency, browser, and concurrent sessions. The project targets a lightweight self-hosted deployment, but does not promise a fixed CPU, memory, frame-rate, or latency figure across machines.

## Runtime design

- FastAPI and Uvicorn provide the application and WebSocket endpoints.
- SQLite WAL stores application state.
- System sampling is demand-aware so monitoring work can be reduced when no dashboard is active.
- Overview and Monitoring views update live metrics in place rather than rebuilding the entire interface for every sample.
- Terminal sessions use platform-specific PTY/ConPTY support.
- Remote desktop uses RFB/noVNC with host-side capture adapters.

## Remote desktop quality profiles

| Profile | RFB quality level | Compression level | Intended use |
|---|---:|---:|---|
| Low | 3 | 7 | Constrained or higher-latency links |
| Balanced (default) | 6 | 3 | General LAN and private VPN use |
| High | 9 | 0 | Clearer text/UI on faster networks |

These are configuration presets, not guaranteed bandwidth or frame-rate targets. Higher image quality may increase network use and host processing.

## Relay overhead

The optional encrypted relay uses AES-GCM authenticated encryption. Each protected payload includes a 12-byte nonce and a 16-byte authentication tag in addition to the application payload. Actual throughput depends on browser/host cryptographic implementation, network path, frame size, and host load.

## Practical tuning

- Start with Balanced quality and lower it on constrained networks.
- Reduce desktop resolution if the host CPU or network becomes saturated.
- Prefer a private LAN/VPN path when available.
- Close terminal sessions and browser tabs that are no longer needed.
- Monitor the host while using remote desktop; a browser dashboard cannot remove the cost of screen capture and encoding.

No benchmark figure in this guide should be interpreted as a universal performance guarantee.
