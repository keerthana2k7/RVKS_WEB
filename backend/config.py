import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent

# Optional lightweight .env loader (does not override already-set environment variables)
def _load_dotenv_file(env_path: Path) -> None:
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


_load_dotenv_file(PROJECT_ROOT / ".env")

MIN_SECRET_KEY_LENGTH = 32
_PLACEHOLDER_MARKERS = (
    "replace_with",
    "change_me",
    "changeme",
    "your_secret",
    "example",
    "rvks_secret_token_key",
)


def get_env_mode() -> str:
    return os.environ.get("RVKS_ENV", "production").strip().lower()


def is_production() -> bool:
    return get_env_mode() != "development"


def get_secret_key() -> str:
    """Return the signing secret key, failing closed if missing or insecure."""
    secret = os.environ.get("RVKS_SECRET_KEY", "").strip()
    if not secret:
        raise RuntimeError(
            "RVKS_SECRET_KEY is not configured. Set a cryptographically random value "
            "(at least 32 characters) in the environment or .env before starting the server. "
            "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(48))\""
        )
    if len(secret) < MIN_SECRET_KEY_LENGTH:
        raise RuntimeError(
            f"RVKS_SECRET_KEY is too short ({len(secret)} chars). "
            f"Minimum required length is {MIN_SECRET_KEY_LENGTH} characters."
        )
    lower = secret.lower()
    if any(marker in lower for marker in _PLACEHOLDER_MARKERS):
        raise RuntimeError(
            "RVKS_SECRET_KEY appears to be a placeholder or previously compromised key. "
            "Generate a unique secret before starting the server."
        )
    return secret


def get_token_ttl_seconds() -> int:
    raw = os.environ.get("RVKS_TOKEN_TTL_SECONDS", "28800").strip()
    try:
        ttl = int(raw)
    except ValueError:
        ttl = 28800
    # Enforce safe bounds: between 5 minutes and 24 hours
    return max(300, min(ttl, 86400))


def get_cookie_secure() -> bool:
    raw = os.environ.get("RVKS_COOKIE_SECURE")
    if raw is not None and raw.strip() != "":
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return is_production()


def get_allowed_origins() -> list[str]:
    raw = os.environ.get("RVKS_ALLOWED_ORIGINS", "").strip()
    if not raw:
        return []
    origins = []
    for item in raw.split(","):
        cleaned = item.strip().rstrip("/")
        if cleaned and cleaned != "*":
            origins.append(cleaned)
    return origins


def get_login_rate_limit() -> tuple[int, int, int]:
    """Returns (max_attempts, window_seconds, lockout_seconds)."""
    def _pos_int(name: str, default: int, lo: int, hi: int) -> int:
        try:
            val = int(os.environ.get(name, str(default)).strip())
        except ValueError:
            val = default
        return max(lo, min(val, hi))

    return (
        _pos_int("RVKS_LOGIN_MAX_ATTEMPTS", 5, 3, 20),
        _pos_int("RVKS_LOGIN_WINDOW_SECONDS", 300, 60, 3600),
        _pos_int("RVKS_LOGIN_LOCKOUT_SECONDS", 900, 60, 86400),
    )


def get_database_path() -> str:
    return os.environ.get("DATABASE_PATH", str(BASE_DIR / "database" / "farm.db"))


def get_trust_proxy() -> bool:
    return os.environ.get("RVKS_TRUST_PROXY", "false").strip().lower() in ("1", "true", "yes", "on")
