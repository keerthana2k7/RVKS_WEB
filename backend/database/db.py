import sqlite3
import os
import contextlib
from typing import Generator, Any, Dict, Optional

DB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.environ.get("DATABASE_PATH", os.path.join(DB_DIR, "farm.db"))
SCHEMA_FILE = os.path.join(DB_DIR, "schema.sql")


def dict_factory(cursor: sqlite3.Cursor, row: tuple) -> Dict[str, Any]:
    """Converts a SQLite query row into a standard Python dictionary."""
    fields = [col[0] for col in cursor.description]
    return {key: value for key, value in zip(fields, row)}


def _get_db_file() -> str:
    return DB_FILE


@contextlib.contextmanager
def get_db() -> Generator[sqlite3.Connection, None, None]:
    """Context manager for obtaining a database connection with WAL mode and foreign keys enabled."""
    conn = sqlite3.connect(_get_db_file(), timeout=30.0)
    conn.row_factory = dict_factory
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate_security_schema(conn: sqlite3.Connection) -> None:
    """Safely adds security columns/tables to existing databases without touching farm data."""
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(users)")
    existing_cols = {row["name"] for row in cur.fetchall()}

    alterations = [
        ("token_version", "INTEGER NOT NULL DEFAULT 1"),
        ("password_changed_at", "TIMESTAMP"),
        ("failed_login_attempts", "INTEGER NOT NULL DEFAULT 0"),
        ("locked_until", "TIMESTAMP"),
    ]
    for col_name, col_def in alterations:
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS revoked_tokens (
            jti VARCHAR(64) PRIMARY KEY,
            user_id INTEGER,
            expires_at INTEGER NOT NULL,
            revoked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS login_attempts (
            attempt_key VARCHAR(160) PRIMARY KEY,
            attempts INTEGER NOT NULL DEFAULT 0,
            window_start INTEGER NOT NULL,
            locked_until INTEGER
        )
        """
    )


def init_db(force: bool = False) -> None:
    """Initializes the database using schema.sql and applies safe additive migrations."""
    db_path = _get_db_file()
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with get_db() as conn:
        with open(SCHEMA_FILE, "r", encoding="utf-8") as f:
            schema_script = f.read()
        conn.executescript(schema_script)
        _migrate_security_schema(conn)
    print(f"[DB] Initialized database at: {db_path}")


def log_audit(
    action: str,
    module: str,
    record_id: Optional[str] = None,
    details: Optional[str] = None,
    user_id: Optional[int] = None,
    username: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None
) -> None:
    """Records an audit log entry. If conn is provided, executes within the active transaction."""
    sql = """
        INSERT INTO audit_logs (user_id, username, action, module, record_id, details)
        VALUES (?, ?, ?, ?, ?, ?)
    """
    params = (
        user_id,
        username or "system",
        action,
        module,
        str(record_id) if record_id else None,
        details or ""
    )
    if conn:
        conn.execute(sql, params)
    else:
        with get_db() as local_conn:
            local_conn.execute(sql, params)


if __name__ == "__main__":
    init_db()
