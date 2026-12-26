from flask import Blueprint, request, jsonify, g, make_response
import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import urlparse
from werkzeug.security import check_password_hash, generate_password_hash

from config import (
    get_allowed_origins,
    get_cookie_secure,
    get_login_rate_limit,
    get_secret_key,
    get_token_ttl_seconds,
    get_trust_proxy,
)
from database.db import get_db, log_audit
from security import is_strong_password_hash, validate_password_strength

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

SESSION_COOKIE_NAME = "rvks_session"
CSRF_COOKIE_NAME = "rvks_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
ALLOWED_ADMIN_ROLES = ("owner_admin", "admin")
_STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Dummy scrypt hash for constant-time rejection when username does not exist
_DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(24), method="scrypt:32768:8:1", salt_length=16)


def hash_password(password: str) -> str:
    """Hash a password with per-user random salt using memory-hard scrypt."""
    return generate_password_hash(password, method="scrypt:32768:8:1", salt_length=16)


def verify_password(stored_hash: str, password: str) -> bool:
    """Strictly verify only modern salted password hashes (rejects legacy raw SHA-256)."""
    if not is_strong_password_hash(stored_hash):
        return False
    try:
        return check_password_hash(stored_hash, password)
    except Exception:
        return False


def create_token(user_id: int, username: str, role: str, token_version: int = 1, ttl_seconds: int | None = None) -> str:
    now = int(time.time())
    ttl = get_token_ttl_seconds() if ttl_seconds is None else ttl_seconds
    payload = {
        "jti": secrets.token_hex(16),
        "user_id": user_id,
        "username": username,
        "role": role,
        "tv": int(token_version),
        "iat": now,
        "exp": now + ttl,
    }
    secret_key = get_secret_key()
    payload_b64 = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("utf-8").rstrip("=")
    sig = hmac.new(secret_key.encode("utf-8"), payload_b64.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def verify_token(token: str):
    if not token or not isinstance(token, str) or "." not in token:
        return None
    try:
        secret_key = get_secret_key()
        payload_b64, sig = token.split(".", 1)
        expected_sig = hmac.new(secret_key.encode("utf-8"), payload_b64.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("utf-8")).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        if not payload.get("jti") or not payload.get("user_id"):
            return None
        exp = payload.get("exp")
        if not isinstance(exp, (int, float)) or exp <= time.time():
            return None
        return payload
    except Exception:
        return None


def _get_client_ip() -> str:
    if get_trust_proxy():
        fwd = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        if fwd:
            return fwd[:64]
    return (request.remote_addr or "unknown")[:64]


def _check_rate_limit(conn, key: str) -> tuple[bool, int]:
    """Returns (allowed, retry_after_seconds)."""
    max_attempts, window_secs, _ = get_login_rate_limit()
    now = int(time.time())
    cur = conn.cursor()
    cur.execute("SELECT attempts, window_start, locked_until FROM login_attempts WHERE attempt_key = ?", (key,))
    row = cur.fetchone()
    if not row:
        return True, 0
    if row["locked_until"] and row["locked_until"] > now:
        return False, int(row["locked_until"] - now)
    if now - row["window_start"] > window_secs:
        cur.execute("DELETE FROM login_attempts WHERE attempt_key = ?", (key,))
        return True, 0
    if row["attempts"] >= max_attempts:
        return False, max(1, int(window_secs - (now - row["window_start"])))
    return True, 0


def _record_failed_attempt(conn, key: str) -> None:
    max_attempts, window_secs, lockout_secs = get_login_rate_limit()
    now = int(time.time())
    cur = conn.cursor()
    cur.execute("SELECT attempts, window_start FROM login_attempts WHERE attempt_key = ?", (key,))
    row = cur.fetchone()
    if not row or (now - row["window_start"] > window_secs):
        cur.execute(
            """
            INSERT INTO login_attempts (attempt_key, attempts, window_start, locked_until)
            VALUES (?, 1, ?, NULL)
            ON CONFLICT(attempt_key) DO UPDATE SET
                attempts = 1,
                window_start = excluded.window_start,
                locked_until = NULL
            """,
            (key, now),
        )
        return
    attempts = int(row["attempts"]) + 1
    locked_until = now + lockout_secs if attempts >= max_attempts else None
    cur.execute(
        "UPDATE login_attempts SET attempts = ?, locked_until = ? WHERE attempt_key = ?",
        (attempts, locked_until, key),
    )


def _clear_rate_limit(conn, key: str) -> None:
    conn.execute("DELETE FROM login_attempts WHERE attempt_key = ?", (key,))


def _extract_request_token() -> tuple[str, str]:
    """Extract auth token from Authorization header or HttpOnly cookie (never query string)."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip(), "bearer"
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME, "").strip()
    if cookie_token:
        return cookie_token, "cookie"
    return "", "none"


def _origin_is_same_or_allowed() -> bool:
    origin = request.headers.get("Origin")
    if not origin:
        referer = request.headers.get("Referer")
        if not referer:
            return True
        parsed = urlparse(referer)
        if not parsed.scheme or not parsed.netloc:
            return False
        origin = f"{parsed.scheme}://{parsed.netloc}"
    origin = origin.rstrip("/")
    allowed = set(get_allowed_origins())
    host_origin = request.host_url.rstrip("/")
    allowed.add(host_origin)
    return origin in allowed


def _validate_csrf_for_cookie_auth() -> bool:
    if request.method not in _STATE_CHANGING_METHODS:
        return True
    if not _origin_is_same_or_allowed():
        return False
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
    csrf_header = request.headers.get(CSRF_HEADER_NAME, "")
    if not csrf_cookie or not csrf_header:
        return False
    return hmac.compare_digest(csrf_cookie, csrf_header)


def _set_auth_cookies(response, token: str, csrf_token: str) -> None:
    ttl = get_token_ttl_seconds()
    secure = get_cookie_secure()
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        max_age=ttl,
        httponly=True,
        secure=secure,
        samesite="Lax",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE_NAME,
        csrf_token,
        max_age=ttl,
        httponly=False,
        secure=secure,
        samesite="Lax",
        path="/",
    )


def _clear_auth_cookies(response) -> None:
    secure = get_cookie_secure()
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", samesite="Lax", secure=secure, httponly=True)
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", samesite="Lax", secure=secure)


def _authenticate_request():
    token, source = _extract_request_token()
    if not token:
        return None, (jsonify({"error": "Admin authentication required. Please log in as Farm Owner / Admin."}), 401)

    user_data = verify_token(token)
    if not user_data:
        return None, (jsonify({"error": "Invalid or expired session. Please log in again."}), 401)

    if user_data.get("role") not in ALLOWED_ADMIN_ROLES:
        return None, (jsonify({"error": "Access denied. Only Farm Owner / Admin can access this system."}), 403)

    if source == "cookie" and not _validate_csrf_for_cookie_auth():
        return None, (jsonify({"error": "CSRF validation failed. Please refresh and try again."}), 403)

    now = int(time.time())
    with get_db() as conn:
        cur = conn.cursor()
        # Opportunistically clean expired revocations
        cur.execute("DELETE FROM revoked_tokens WHERE expires_at <= ?", (now,))
        cur.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (user_data["jti"],))
        if cur.fetchone():
            return None, (jsonify({"error": "Session has been revoked. Please log in again."}), 401)

        cur.execute(
            "SELECT id, username, full_name, role, status, token_version FROM users WHERE id = ?",
            (user_data["user_id"],),
        )
        db_user = cur.fetchone()
        if not db_user:
            return None, (jsonify({"error": "Session invalid. Account not found."}), 401)
        if db_user["role"] not in ALLOWED_ADMIN_ROLES:
            return None, (jsonify({"error": "Access denied. Only Farm Owner / Admin can access this system."}), 403)
        if db_user["status"] != "active":
            return None, (jsonify({"error": "Account is deactivated or requires credential rotation."}), 401)
        if int(db_user.get("token_version") or 1) != int(user_data.get("tv") or 0):
            return None, (jsonify({"error": "Session expired due to security update. Please log in again."}), 401)

    user_data["full_name"] = db_user.get("full_name", "Farm Owner")
    user_data["username"] = db_user["username"]
    user_data["role"] = db_user["role"]
    user_data["auth_source"] = source
    return user_data, None


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user_data, err = _authenticate_request()
        if err:
            return err
        g.user = user_data
        return f(*args, **kwargs)
    return decorated


# Single-role architecture: admin_required enforces the exact same verified owner_admin gate.
admin_required = login_required


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid request payload."}), 400

    username = str(data.get("username") or "").strip()
    password = data.get("password")
    if not isinstance(password, str) or not username or not password:
        return jsonify({"error": "Admin Username and Password are required."}), 400
    if len(username) > 100 or len(password) > 256:
        return jsonify({"error": "Invalid credentials. Admin access only."}), 401

    client_ip = _get_client_ip()
    ip_key = f"ip:{client_ip}"
    acct_key = f"ip:{client_ip}:u:{username.lower()}"

    with get_db() as conn:
        ip_ok, ip_retry = _check_rate_limit(conn, ip_key)
        acct_ok, acct_retry = _check_rate_limit(conn, acct_key)
        if not ip_ok or not acct_ok:
            retry_after = max(ip_retry, acct_retry, 60)
            resp = jsonify({"error": "Too many failed login attempts. Please try again later."})
            resp.headers["Retry-After"] = str(retry_after)
            return resp, 429

        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, username, full_name, role, status, password_hash, token_version
            FROM users
            WHERE LOWER(username) = LOWER(?)
            """,
            (username,),
        )
        user = cursor.fetchone()

        if not user:
            # Constant-time dummy check to prevent username enumeration timing oracle
            check_password_hash(_DUMMY_HASH, password)
            _record_failed_attempt(conn, ip_key)
            _record_failed_attempt(conn, acct_key)
            log_audit("Failed Login", "Auth", None, f"Failed login attempt from {client_ip}", username="anonymous", conn=conn)
            return jsonify({"error": "Invalid credentials. Admin access only."}), 401

        if not verify_password(user.get("password_hash", ""), password):
            _record_failed_attempt(conn, ip_key)
            _record_failed_attempt(conn, acct_key)
            log_audit(
                "Failed Login",
                "Auth",
                user["id"],
                f"Failed login attempt from {client_ip}",
                user_id=user["id"],
                username=user["username"],
                conn=conn,
            )
            return jsonify({"error": "Invalid credentials. Admin access only."}), 401

        if user.get("role") not in ALLOWED_ADMIN_ROLES:
            _record_failed_attempt(conn, ip_key)
            return jsonify({"error": "Access denied. Only Farm Owner / Admin has access to this system."}), 403

        if user["status"] != "active":
            return jsonify({"error": "Admin account is deactivated. Contact the farm owner to rotate credentials."}), 403

        _clear_rate_limit(conn, ip_key)
        _clear_rate_limit(conn, acct_key)

        token_version = int(user.get("token_version") or 1)
        token = create_token(user["id"], user["username"], user["role"], token_version=token_version)
        csrf_token = secrets.token_urlsafe(32)
        log_audit(
            "Admin Login",
            "Auth",
            user["id"],
            f"Farm Owner logged in from {client_ip}",
            user_id=user["id"],
            username=user["username"],
            conn=conn,
        )

    resp = make_response(
        jsonify(
            {
                "message": "Admin authentication successful",
                "token": token,
                "csrf_token": csrf_token,
                "user": {
                    "id": user["id"],
                    "username": user["username"],
                    "full_name": user["full_name"],
                    "role": "owner_admin",
                },
            }
        )
    )
    _set_auth_cookies(resp, token, csrf_token)
    return resp


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    with get_db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO revoked_tokens (jti, user_id, expires_at) VALUES (?, ?, ?)",
            (g.user["jti"], g.user["user_id"], int(g.user["exp"])),
        )
        log_audit(
            "Admin Logout",
            "Auth",
            g.user.get("user_id"),
            "Admin logged out and session token revoked",
            user_id=g.user.get("user_id"),
            username=g.user.get("username"),
            conn=conn,
        )
    resp = make_response(jsonify({"message": "Logged out successfully"}))
    _clear_auth_cookies(resp)
    return resp


@auth_bp.route("/change-password", methods=["POST"])
@login_required
def change_password():
    data = request.get_json(silent=True) or {}
    current_password = data.get("current_password")
    new_password = data.get("new_password")

    if not isinstance(current_password, str) or not isinstance(new_password, str):
        return jsonify({"error": "Current password and new password are required."}), 400

    ok, msg = validate_password_strength(new_password, g.user.get("username", ""))
    if not ok:
        return jsonify({"error": msg}), 400
    if current_password == new_password:
        return jsonify({"error": "New password must be different from the current password."}), 400

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, username, full_name, role, password_hash, token_version FROM users WHERE id = ?",
            (g.user["user_id"],),
        )
        user = cur.fetchone()
        if not user or not verify_password(user["password_hash"], current_password):
            return jsonify({"error": "Current password is incorrect."}), 401

        new_hash = hash_password(new_password)
        new_tv = int(user.get("token_version") or 1) + 1
        now_iso = datetime.now(timezone.utc).isoformat()
        cur.execute(
            """
            UPDATE users
            SET password_hash = ?, token_version = ?, password_changed_at = ?
            WHERE id = ?
            """,
            (new_hash, new_tv, now_iso, user["id"]),
        )
        cur.execute(
            "INSERT OR IGNORE INTO revoked_tokens (jti, user_id, expires_at) VALUES (?, ?, ?)",
            (g.user["jti"], user["id"], int(g.user["exp"])),
        )
        log_audit(
            "Password Rotated",
            "Auth",
            user["id"],
            "Admin password updated and prior sessions invalidated",
            user_id=user["id"],
            username=user["username"],
            conn=conn,
        )

    new_token = create_token(user["id"], user["username"], user["role"], token_version=new_tv)
    new_csrf = secrets.token_urlsafe(32)
    resp = make_response(
        jsonify(
            {
                "message": "Password updated successfully. All previous sessions have been invalidated.",
                "token": new_token,
                "csrf_token": new_csrf,
            }
        )
    )
    _set_auth_cookies(resp, new_token, new_csrf)
    return resp


@auth_bp.route("/sessions/revoke-all", methods=["POST"])
@login_required
def revoke_all_sessions():
    with get_db() as conn:
        conn.execute("UPDATE users SET token_version = token_version + 1 WHERE id = ?", (g.user["user_id"],))
        conn.execute(
            "INSERT OR IGNORE INTO revoked_tokens (jti, user_id, expires_at) VALUES (?, ?, ?)",
            (g.user["jti"], g.user["user_id"], int(g.user["exp"])),
        )
        log_audit(
            "All Sessions Revoked",
            "Auth",
            g.user["user_id"],
            "All active admin sessions were invalidated",
            user_id=g.user["user_id"],
            username=g.user["username"],
            conn=conn,
        )
    resp = make_response(jsonify({"message": "All active sessions have been revoked. Please log in again."}))
    _clear_auth_cookies(resp)
    return resp


@auth_bp.route("/me", methods=["GET"])
@login_required
def me():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username, full_name, role, status, password_changed_at, created_at FROM users WHERE id = ?",
            (g.user["user_id"],),
        )
        user = cursor.fetchone()
        if not user:
            return jsonify({"error": "Admin user not found"}), 404
        return jsonify({"user": user})


@auth_bp.route("/status", methods=["GET"])
@login_required
def status():
    return jsonify(
        {
            "status": "authenticated",
            "role": "owner_admin",
            "username": g.user.get("username"),
            "user_id": g.user.get("user_id"),
            "csrf_token": request.cookies.get(CSRF_COOKIE_NAME, ""),
        }
    )
