# Contributing to RemotelyDEX

Thanks for considering a contribution!

## Before opening a change

1. Search existing issues and pull requests for related work.
2. For a substantial feature or architecture change, open an issue first to agree on scope.
3. Keep changes focused and preserve existing working behavior.
4. Never include passwords, setup secrets, session cookies, private keys, database files, or personal host data.

## Development setup

- Python 3.10 or newer.
- Install runtime dependencies with `python -m pip install -r requirements.txt`.
- Node.js 20 or newer is used by CI for frontend syntax checks.
- Read [the architecture guide](docs/ARCHITECTURE.md) and [security threat model](docs/SECURITY-THREAT-MODEL.md) before changing authentication, relay, terminal, desktop, or power-control code.

## Validation

Run the relevant tests for the code you changed. The CI workflow is the source of truth for the full cross-platform matrix:

- `.github/workflows/ci.yml`
- `.github/workflows/pages.yml`

For behavior that differs by host OS, add a regression test and state which platform it covers. Do not weaken or skip an existing assertion simply to make CI green.

## Pull requests

A useful pull request includes:
- What changed and why.
- User-visible impact.
- Tests executed and their results.
- Platform-specific behavior or limitations.
- Screenshots only when they show the actual current application.
- Any documentation or migration changes.

Keep pull requests small enough to review. Do not include unrelated formatting churn.

## Product scope

Nemo integration belongs within the Desktop experience. Do not add a separate standalone Files/file-sharing feature or reintroduce removed Files APIs and UI.

## License

By submitting a contribution, you agree that it is distributed under the repository's MIT License.
