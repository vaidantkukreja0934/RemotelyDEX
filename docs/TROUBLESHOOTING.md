# RemotelyDEX Troubleshooting

Start with the host service logs and the in-app Diagnostics view. Redact passwords, setup secrets, cookies, recovery codes, private keys, and public relay tokens before sharing logs.

## The local page does not open

1. Confirm the installer completed without an error.
2. Check that the service is running using the platform-specific instructions in [INSTALL.md](INSTALL.md).
3. Confirm that port `8770` is not already occupied by another application.
4. On Linux, inspect `journalctl --user -u remotelydex -f`.

The default local address is `http://127.0.0.1:8770`.

## Remote desktop is unavailable

- **Linux:** Confirm you are logged into an X11 desktop session and that `x11vnc` is installed. Wayland-only capture is not currently supported.
- **Windows:** Run the host in the interactive user session; secure desktop/UAC prompts are not captured as ordinary desktop content.
- **macOS:** Grant Screen Recording and Accessibility permissions to the host process, then restart the app if macOS requests it.
- Check the Desktop diagnostics and selected quality profile.

## Terminal does not open or accept input

- Confirm the host platform's shell is available.
- Check whether the terminal session is still listed and reconnect if it has ended.
- Inspect service logs for PTY/ConPTY startup or permission errors.
- Do not paste untrusted commands into a remote terminal.

## Passkeys do not register or sign in

Passkeys require HTTPS or localhost and an exact match between the browser origin and the configured WebAuthn RP ID. Check reverse-proxy host forwarding and the `RDX_RP_ID` / `RDX_RP_ORIGIN` settings used by your deployment.

## Remote access works locally but not away from home

- Verify private VPN connectivity first.
- Confirm the reverse proxy terminates TLS and forwards WebSocket upgrades.
- Remember that public access is disabled by default.
- If using the optional relay, verify its public URL, TLS certificate, allowed origins, and host pairing state.

Do not expose the local HTTP listener directly to the public internet.

## After an upgrade

- Read the upgrader output for backup, health-check, and rollback status.
- Confirm the service is running and the local health/API page responds.
- If recovery is needed, make a separate copy of the data directory before restoring application files.
- Never delete the data directory as a generic troubleshooting step.

## Still stuck?

Open a [GitHub issue](https://github.com/vaidantkukreja0934/RemotelyDEX/issues/new/choose) with your host OS, RemotelyDEX version/commit, install method, relevant redacted logs, and exact reproduction steps.
