#!/bin/sh
# RVKS WEB Pre-Commit Security Hook
# Blocks commits containing detected secrets, .env files, or SQLite databases.

set -e

if ! command -v gitleaks >/dev/null 2>&1; then
  echo "[SECURITY] ERROR: gitleaks is not installed or not on PATH."
  echo "[SECURITY] Install gitleaks (https://github.com/gitleaks/gitleaks) before committing."
  exit 1
fi

# Block staged sensitive files directly (POSIX-compatible ERE)
STAGED_SENSITIVE=$(git diff --cached --name-only --diff-filter=ACM | grep -E '(^|/)\.env($|\.)|\.(db|sqlite|sqlite3|pem|key|p12|pfx|bundle)$' | grep -vE '(^|/)\.env\.example$' || true)
if [ -n "$STAGED_SENSITIVE" ]; then
  echo "[SECURITY] Commit blocked: staged sensitive file(s) detected:"
  echo "$STAGED_SENSITIVE"
  exit 1
fi

CONFIG_ARG=""
if [ -f ".gitleaks.toml" ]; then
  CONFIG_ARG="--config .gitleaks.toml"
fi

echo "[SECURITY] Running Gitleaks on staged changes (redacted)..."
gitleaks git --staged --redact --no-banner $CONFIG_ARG
