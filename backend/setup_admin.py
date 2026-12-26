"""
Secure Administrator Setup, Credential Rotation & Legacy Account Invalidation CLI.

Usage examples (never pass passwords directly on the command line):
  Interactive first-time setup:
    python backend/setup_admin.py setup

  Interactive credential rotation (preserves account ID and all farm data):
    python backend/setup_admin.py rotate

  Invalidate any legacy weak-hash accounts (non-destructive, marks disabled):
    python backend/setup_admin.py invalidate-legacy

Non-interactive automation / deployment mode:
  Set RVKS_NEW_ADMIN_USERNAME, RVKS_NEW_ADMIN_PASSWORD, and optionally
  RVKS_NEW_ADMIN_FULL_NAME in environment variables before running `setup` or `rotate`.
"""

import argparse
import getpass
import os
import sys
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from database.db import get_db, init_db, log_audit
from security import (
    is_strong_password_hash,
    validate_password_strength,
    validate_username,
)

DISABLED_SENTINEL = "!DISABLED_ROTATION_REQUIRED!"


def _hash_password_secure(password: str) -> str:
    return generate_password_hash(password, method="scrypt:32768:8:1", salt_length=16)


def _read_credentials(require_full_name: bool = True) -> tuple[str, str, str]:
    username = os.environ.get("RVKS_NEW_ADMIN_USERNAME", "").strip()
    password = os.environ.get("RVKS_NEW_ADMIN_PASSWORD", "")
    full_name = os.environ.get("RVKS_NEW_ADMIN_FULL_NAME", "").strip()

    if not username:
        username = input("Enter new unique Farm Owner/Admin username: ").strip()
    ok, msg = validate_username(username)
    if not ok:
        raise ValueError(msg)

    if not password:
        password = getpass.getpass("Enter strong password (min 12 chars): ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            raise ValueError("Passwords do not match.")
    ok, msg = validate_password_strength(password, username)
    if not ok:
        raise ValueError(msg)

    if require_full_name and not full_name:
        full_name = input("Enter Farm Owner display name [Farm Owner (Admin)]: ").strip()
    if not full_name:
        full_name = "Farm Owner (Admin)"

    return username, password, full_name


def cmd_setup() -> int:
    init_db()
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) as count FROM users WHERE role IN ('owner_admin', 'admin')")
        existing = cur.fetchone()["count"]
        if existing > 0:
            print(
                "[SETUP] An administrator account already exists. "
                "Use `python backend/setup_admin.py rotate` to replace compromised credentials "
                "without deleting operational data or account relationships."
            )
            return 1

        username, password, full_name = _read_credentials(require_full_name=True)
        pw_hash = _hash_password_secure(password)
        now = datetime.now(timezone.utc).isoformat()
        cur.execute(
            """
            INSERT INTO users (username, password_hash, full_name, role, status, token_version, password_changed_at, failed_login_attempts, locked_until)
            VALUES (?, ?, ?, 'owner_admin', 'active', 1, ?, 0, NULL)
            """,
            (username, pw_hash, full_name, now),
        )
        user_id = cur.lastrowid
        log_audit(
            "Admin Account Configured",
            "Auth",
            user_id,
            "Initial administrator configured securely via setup_admin CLI",
            user_id=user_id,
            username=username,
            conn=conn,
        )
    print(f"[SETUP] Administrator account configured (id={user_id}). Previous/default credentials are not present.")
    return 0


def cmd_rotate() -> int:
    init_db()
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, role, status, token_version FROM users WHERE role IN ('owner_admin', 'admin') ORDER BY id ASC LIMIT 1"
        )
        admin = cur.fetchone()
        if not admin:
            print("[ROTATE] No existing administrator account found. Run `setup` instead.")
            return 1

        username, password, full_name = _read_credentials(require_full_name=True)
        pw_hash = _hash_password_secure(password)
        now = datetime.now(timezone.utc).isoformat()
        new_tv = (admin.get("token_version") or 1) + 1

        cur.execute(
            """
            UPDATE users
            SET username = ?,
                password_hash = ?,
                full_name = ?,
                status = 'active',
                token_version = ?,
                password_changed_at = ?,
                failed_login_attempts = 0,
                locked_until = NULL
            WHERE id = ?
            """,
            (username, pw_hash, full_name, new_tv, now, admin["id"]),
        )
        cur.execute("DELETE FROM revoked_tokens WHERE user_id = ?", (admin["id"],))
        log_audit(
            "Admin Credentials Rotated",
            "Auth",
            admin["id"],
            "Administrator credentials rotated and all prior sessions invalidated via setup_admin CLI",
            user_id=admin["id"],
            username=username,
            conn=conn,
        )
    print(
        f"[ROTATE] Administrator account (id={admin['id']}) rotated successfully. "
        f"All prior tokens/sessions invalidated (token_version={new_tv})."
    )
    return 0


def cmd_invalidate_legacy() -> int:
    init_db()
    invalidated = 0
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, username, password_hash, token_version FROM users")
        rows = cur.fetchall()
        now = datetime.now(timezone.utc).isoformat()
        for row in rows:
            if not is_strong_password_hash(row.get("password_hash")):
                new_tv = (row.get("token_version") or 1) + 1
                cur.execute(
                    """
                    UPDATE users
                    SET password_hash = ?,
                        status = 'disabled',
                        token_version = ?,
                        password_changed_at = ?,
                        failed_login_attempts = 0,
                        locked_until = NULL
                    WHERE id = ?
                    """,
                    (DISABLED_SENTINEL, new_tv, now, row["id"]),
                )
                log_audit(
                    "Legacy Credential Invalidated",
                    "Auth",
                    row["id"],
                    "Weak/legacy password hash invalidated and account disabled pending owner rotation",
                    user_id=row["id"],
                    username="system",
                    conn=conn,
                )
                invalidated += 1
    print(f"[INVALIDATE] Disabled and invalidated {invalidated} account(s) with legacy/weak password hashes.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="RVKS WEB Secure Administrator Setup & Rotation Tool")
    parser.add_argument(
        "action",
        choices=["setup", "rotate", "invalidate-legacy"],
        help="Action to perform",
    )
    args = parser.parse_args()
    try:
        if args.action == "setup":
            return cmd_setup()
        if args.action == "rotate":
            return cmd_rotate()
        if args.action == "invalidate-legacy":
            return cmd_invalidate_legacy()
        return 1
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
