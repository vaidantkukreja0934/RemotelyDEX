# RemotelyDEX v1.0.4 — Installation, Upgrade, Rollback & Recovery

## Requirements
- Linux host (Ubuntu / Linux Mint / Debian) with Python 3.10+
- Python packages: `fastapi`, `uvicorn`, `wsproto`, `cryptography`
- For Remote Desktop: an X11 desktop session + `x11vnc` (optional `xrandr` for multi-monitor info)
- Optional: `tailscale` for Private VPN access

## Fresh Installation
Run the self-extracting transactional installer:
```bash
bash dist/install-remotelydex.sh
```
The installer:
1. Verifies the embedded archive SHA-256 checksum before touching disk.
2. Extracts and compiles Python modules in a temporary staging directory.
3. Preserves any existing `~/.local/share/remotelydex/data/` database and accounts.
4. Installs the application to `~/.local/share/remotelydex/app/`.
5. Configures and starts the `remotelydex.service` systemd user unit (listening on `127.0.0.1:8770`).
6. Prints the one-time setup code on first run.

## First-Run Setup
1. Open `http://127.0.0.1:8770` (or via Tailscale/SSH tunnel) in any modern browser.
2. Enter the one-time setup code printed by the installer (or run `python3 ~/.local/share/remotelydex/app/server/app.py --show-setup-secret`).
3. Choose your username, display name, and password (minimum 8 characters).
4. The setup secret is immediately deleted after the administrator account is created.

## Safe In-Place Upgrade & Automatic Rollback
```bash
bash dist/remotelydex-upgrade.sh
```
- Verifies archive SHA-256 and every individual file hash before modifying the live app.
- Never touches `~/.local/share/remotelydex/data/` (accounts, passwords, MFA, sessions, settings are preserved).
- Backs up the previous application to `~/.local/share/remotelydex/backups/upgrade-<timestamp>/old/`.
- Restarts `remotelydex` and health-checks `/api/state`. If the health check fails, it automatically restores the backup.
- For offline/headless dry runs without systemd, set `RDX_NO_RESTART=1` (exits cleanly with status `0` after file staging/verification).

## Running the Standalone Relay Server (Optional Public Access)
To self-host the authenticated zero-trust relay (`src/relay/relay_server.py`) behind a TLS reverse proxy:
```bash
python3 ~/.local/share/remotelydex/app/relay/relay_server.py --host 127.0.0.1 --port 8780
```
Set `RDX_RELAY_PUBLIC_URL=https://relay.example.com` and configure `RDX_RELAY_ALLOWED_ORIGINS` as needed.

## Manual Rollback
```bash
cp -a ~/.local/share/remotelydex/backups/upgrade-<timestamp>/old/. ~/.local/share/remotelydex/app/
systemctl --user restart remotelydex
```

## Service Management
```bash
systemctl --user status remotelydex
systemctl --user restart remotelydex
journalctl --user -u remotelydex -f
```

## Account Recovery
If locked out on the host machine, use the guarded recovery utility on a copy of the database or follow the instructions in `tools/recover-owner.py`.

## Uninstallation
```bash
systemctl --user disable --now remotelydex
rm -f ~/.config/systemd/user/remotelydex.service
systemctl --user daemon-reload
rm -rf ~/.local/share/remotelydex/app
# Optional (deletes all user accounts, settings, and keys):
# rm -rf ~/.local/share/remotelydex/data
```


## Windows Installation (v1.0.4)
1. Ensure **Python 3.10+** is installed (`winget install Python.Python.3.12`).
2. Run in PowerShell:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\dist\install-remotelydex.ps1
   ```
3. Data is stored in `%LOCALAPPDATA%\RemotelyDEX\data` and the server runs via the `RemotelyDEX` logon Scheduled Task.
4. To upgrade safely:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\dist\remotelydex-upgrade.ps1
   ```

## macOS Installation (v1.0.4)
1. Ensure **Python 3.10+** is installed (`brew install python@3.12`).
2. Run:
   ```bash
   bash dist/install-remotelydex-macos.sh
   ```
3. Data is stored in `~/Library/Application Support/RemotelyDEX/data` and the server runs via LaunchAgent `~/Library/LaunchAgents/com.remotelydex.server.plist`.
4. Grant **Screen Recording** and **Accessibility** permissions in *System Settings -> Privacy & Security* for remote desktop capture and input.
5. To upgrade safely:
   ```bash
   bash dist/remotelydex-macos-upgrade.sh
   ```
