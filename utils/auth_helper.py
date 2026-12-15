"""
Lightweight local authentication helper for Medilo.

Uses Python stdlib PBKDF2-HMAC-SHA256 password hashing and SQLite-backed
bearer tokens so every user's reports are stored and queried separately.
"""
import hashlib
import hmac
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from utils.session_store import DB_PATH, init_db

PBKDF2_ITERATIONS = 120_000
TOKEN_TTL_DAYS = 14


def _hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS
    ).hex()
    return f"{salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected = stored_hash.split("$", 1)
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS
    ).hex()
    return hmac.compare_digest(actual, expected)


def _issue_token(conn: sqlite3.Connection, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(timezone.utc) + timedelta(days=TOKEN_TTL_DAYS)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    conn.execute(
        "INSERT INTO auth_tokens (token, user_id, expires_at) VALUES (?, ?, ?)",
        (token, user_id, expires_at),
    )
    return token


def register_user(username: str, password: str, display_name: str = "") -> tuple[dict | None, str | None]:
    """Create a local user account and return ({token, user}, None) or (None, error)."""
    clean_username = (username or "").strip().lower()
    clean_display = (display_name or "").strip() or (username or "").strip()
    if len(clean_username) < 3:
        return None, "Username must be at least 3 characters."
    if len(password or "") < 6:
        return None, "Password must be at least 6 characters."

    init_db()
    user_id = f"usr-{uuid.uuid4().hex[:12]}"
    pw_hash = _hash_password(password)

    try:
        with sqlite3.connect(DB_PATH) as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE username = ?", (clean_username,)
            ).fetchone()
            if existing:
                return None, "Username is already registered."

            conn.execute(
                "INSERT INTO users (id, username, display_name, password_hash) VALUES (?, ?, ?, ?)",
                (user_id, clean_username, clean_display, pw_hash),
            )
            token = _issue_token(conn, user_id)
            conn.commit()
    except sqlite3.IntegrityError:
        return None, "Username is already registered."

    return {
        "token": token,
        "user": {
            "id": user_id,
            "username": clean_username,
            "displayName": clean_display,
        },
    }, None


def login_user(username: str, password: str) -> tuple[dict | None, str | None]:
    """Verify credentials and return ({token, user}, None) or (None, error)."""
    clean_username = (username or "").strip().lower()
    if not clean_username or not password:
        return None, "Username and password are required."

    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT id, username, display_name, password_hash FROM users WHERE username = ?",
            (clean_username,),
        ).fetchone()
        if not row or not _verify_password(password, row[3]):
            return None, "Invalid username or password."

        token = _issue_token(conn, row[0])
        conn.commit()

    return {
        "token": token,
        "user": {
            "id": row[0],
            "username": row[1],
            "displayName": row[2] or row[1],
        },
    }, None


def get_user_by_token(token: str | None) -> dict | None:
    """Resolve an active bearer token to {id, username, displayName}."""
    if not token:
        return None
    init_db()
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.display_name, t.expires_at
            FROM auth_tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token = ?
            """,
            (token,),
        ).fetchone()
        if not row:
            return None
        if row[3] and row[3] < now_str:
            conn.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))
            conn.commit()
            return None
        return {"id": row[0], "username": row[1], "displayName": row[2] or row[1]}


def revoke_token(token: str | None) -> None:
    """Delete a bearer token on sign-out."""
    if not token:
        return
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))
        conn.commit()
