import re
from typing import Any, Optional, Tuple

_COMMON_WEAK_PASSWORDS = {
    "password", "password1", "password123", "12345678", "123456789",
    "1234567890", "qwerty123", "letmein123", "welcome123", "poultry123",
    "rvksfarm", "rvksweb", "changeme123", "owner123",
}

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "|")


def validate_username(username: str) -> Tuple[bool, str]:
    u = (username or "").strip()
    if len(u) < 4 or len(u) > 50:
        return False, "Username must be between 4 and 50 characters."
    if u.lower() in {"admin", "administrator", "root", "user", "test", "owner", "demo"}:
        return False, "Choose a unique username; generic defaults are not allowed."
    if not re.match(r"^[A-Za-z0-9._@-]+$", u):
        return False, "Username may only contain letters, digits, dots, underscores, @, or hyphens."
    return True, ""


def validate_password_strength(password: str, username: str = "") -> Tuple[bool, str]:
    if not password or len(password) < 12:
        return False, "Password must be at least 12 characters long."
    if len(password) > 128:
        return False, "Password must not exceed 128 characters."
    if password.lower() in _COMMON_WEAK_PASSWORDS:
        return False, "Password is too common. Choose a stronger, unique password."
    if username and username.strip().lower() in password.lower():
        return False, "Password must not contain the username."
    has_upper = any(c.isupper() for c in password)
    has_lower = any(c.islower() for c in password)
    has_digit = any(c.isdigit() for c in password)
    has_symbol = any(not c.isalnum() for c in password)
    score = sum([has_upper, has_lower, has_digit, has_symbol])
    if score < 3:
        return False, "Password must include at least 3 of: uppercase letters, lowercase letters, numbers, and symbols."
    return True, ""


def is_strong_password_hash(stored_hash: Optional[str]) -> bool:
    """Only allow modern salted password hashes (scrypt / pbkdf2)."""
    if not stored_hash or not isinstance(stored_hash, str):
        return False
    return stored_hash.startswith("scrypt:") or stored_hash.startswith("pbkdf2:")


def sanitize_csv_cell(value: Any) -> Any:
    """Prevent CSV formula injection (Excel/Calc DDE & formula evaluation)."""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return value
    s = str(value)
    if s and s[0] in _CSV_FORMULA_PREFIXES:
        return "'" + s
    # Also guard cells starting with whitespace followed by formula trigger
    stripped = s.lstrip(" ")
    if stripped and stripped[0] in ("=", "+", "-", "@"):
        return "'" + s
    return s


def parse_positive_int(val: Any, field: str, default: Optional[int] = None, max_val: int = 10_000_000) -> int:
    if val is None or val == "":
        if default is not None:
            return default
        raise ValueError(f"{field} is required.")
    try:
        n = int(val)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a whole number.")
    if n <= 0:
        raise ValueError(f"{field} must be greater than zero.")
    if n > max_val:
        raise ValueError(f"{field} exceeds maximum allowed value.")
    return n


def parse_non_negative_int(val: Any, field: str, default: int = 0, max_val: int = 10_000_000) -> int:
    if val is None or val == "":
        return default
    try:
        n = int(val)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a whole number.")
    if n < 0:
        raise ValueError(f"{field} cannot be negative.")
    if n > max_val:
        raise ValueError(f"{field} exceeds maximum allowed value.")
    return n


def parse_non_negative_float(val: Any, field: str, default: float = 0.0, max_val: float = 1_000_000_000.0) -> float:
    if val is None or val == "":
        return default
    try:
        n = float(val)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a valid number.")
    if n != n or n in (float("inf"), float("-inf")):
        raise ValueError(f"{field} must be a finite number.")
    if n < 0:
        raise ValueError(f"{field} cannot be negative.")
    if n > max_val:
        raise ValueError(f"{field} exceeds maximum allowed value.")
    return n


def parse_positive_float(val: Any, field: str, max_val: float = 1_000_000_000.0) -> float:
    n = parse_non_negative_float(val, field, default=-1.0, max_val=max_val)
    if n <= 0:
        raise ValueError(f"{field} must be greater than zero.")
    return n


def validate_date_str(val: Optional[str], field: str = "date") -> Optional[str]:
    if val is None or str(val).strip() == "":
        return None
    s = str(val).strip()
    if not _DATE_RE.match(s):
        raise ValueError(f"{field} must be in YYYY-MM-DD format.")
    return s


def clamp_limit(raw: Any, default: int = 20, max_limit: int = 200) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return default
    return max(1, min(n, max_limit))
