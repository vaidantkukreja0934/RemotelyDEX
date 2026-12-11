# RemotelyDEX v1.0.3 — Performance and Resource Notes

## 1. Goals

RemotelyDEX is intended to remain practical on modest host computers. Its architecture uses a compact Python service, SQLite, browser-native JavaScript and platform adapters rather than requiring a separate monitoring stack or message broker.

Performance depends on CPU, available memory, desktop resolution, browser, number of viewers, quality profile and network conditions.

## 2. v1.0.3 performance-related changes

- **Native RFB updates:** dirty-row incremental updates reduce unnecessary full-frame transmission when only part of the screen changes.
- **16-bit pixel conversion:** translation-table operations reduce per-pixel Python work. The release changelog reports approximately 9x improvement for the targeted 1080p conversion path; this is a focused implementation benchmark, not a whole-application speed guarantee.
- **Monitoring:** cached/shared samples and demand-aware intervals reduce repeated collection for multiple browser consumers.
- **Network accounting:** Linux counters exclude selected virtual interfaces and avoid counting identified bond/bridge components as independent physical traffic.
- **Connection lifecycle:** viewer/session cleanup is intended to prevent orphaned RFB sockets and unnecessary background work after disconnects.

## 3. Expected resource behaviour

| Workload | Expected behaviour | Main cost drivers |
|---|---|---|
| Service idle | Desktop capture should not run without an active desktop client; housekeeping remains | Python service, database/session maintenance and relay reconnect if enabled |
| Dashboard open | Monitoring uses cached samples and demand-aware collection | Browser rendering and requested telemetry |
| Monitoring active | More frequent samples may be collected while needed | Process scans, OS metric calls and browser updates |
| One desktop viewer | Capture and frame transfer run while connected | Resolution, screen change rate, encoding, quality and network |
| Multiple viewers | Additional connections increase processing/network work | Viewer count, frame distribution and host capture implementation |
| Relay enabled | Host maintains relay connectivity and forwards encrypted messages | Network traffic, cryptographic operations and relay availability |

No universal idle CPU or RAM figure is claimed. Automated tests are not a substitute for a measured benchmark on the target computer.

## 4. Host-specific measurement procedure

For a useful baseline:

1. Record OS, CPU, RAM, Python version and RemotelyDEX commit.
2. Measure the service after startup and after several idle minutes.
3. Record process RSS and CPU over a fixed interval.
4. Repeat with the dashboard open but no active monitoring view.
5. Repeat with monitoring active.
6. Repeat with one desktop viewer, then multiple viewers.
7. Disconnect all clients and confirm CPU, memory, child processes and sockets return to expected idle behaviour.
8. Repeat connect/disconnect cycles to detect memory or process growth.

On Linux, tools such as ps, top or pidstat can help. Compare only measurements taken under equivalent conditions.

## 5. Quality and network trade-offs

Desktop quality profiles trade image detail, compression work, frame rate and bandwidth. Use a lower-bandwidth profile on slower links and a higher-quality profile only when the host and network can sustain it. Static desktop content does not always benefit from a high frame rate.

## 6. Claims not made

This report does not claim a guaranteed idle CPU percentage, memory footprint, maximum frame rate, minimum latency, battery-life improvement or head-to-head benchmark against another remote desktop product. Physical hardware and long-duration measurements are required for those claims.
