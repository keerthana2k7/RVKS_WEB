# Security Policy

## Supported Versions

Only the latest commit on the `main` branch receives security updates.

## Reporting a Vulnerability

If you discover a security vulnerability in **RVKS_WEB**, please do **not** open a public GitHub issue or publish exploit details.

Instead, report it privately to the repository maintainer using **GitHub Private Vulnerability Reporting** (Security tab -> Report a vulnerability).

Please include:
- A concise description of the issue and potential impact.
- Steps to reproduce using an isolated test environment.
- Any suggested remediation (optional).

## Security Practices

- Never commit `.env` files, API keys, private keys, credentials, or SQLite database files (`.db`, `.sqlite`).
- Always configure a unique, randomly generated `RVKS_SECRET_KEY` and configure administrator credentials via `python backend/setup_admin.py setup`.
- Enable the Gitleaks pre-commit hook using `scripts/install-hooks.ps1` before making commits.
- Keep dependencies updated using Dependabot and automated `pip-audit` / OSV-Scanner workflows.
