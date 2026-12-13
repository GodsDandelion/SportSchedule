"""Password hashing and server-side session verification.

The tenant identity comes only from the verified session cookie.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, HTTPException

from .db import db

PBKDF2_ITERATIONS = 260_000
PBKDF2_ALGO = "sha256"
SESSION_COOKIE = "sportschedule_session"
SESSION_TTL_HOURS = 8


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        PBKDF2_ALGO, password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"pbkdf2_{PBKDF2_ALGO}${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_hex, digest_hex = stored.split("$")
        if not algo.startswith("pbkdf2_"):
            return False
        expected = hashlib.pbkdf2_hmac(
            algo[len("pbkdf2_"):],
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
        return hmac.compare_digest(expected, bytes.fromhex(digest_hex))
    except (ValueError, AttributeError):
        return False


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(conn, user_id: str, tenant_id: str) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    created = datetime.now(timezone.utc)
    expires = created + timedelta(hours=SESSION_TTL_HOURS)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, tenant_id, created_at, expires_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (hash_session_token(token), user_id, tenant_id,
         created.isoformat(timespec="seconds"),
         expires.isoformat(timespec="seconds")),
    )
    return token, expires.isoformat(timespec="seconds")


def delete_session(conn, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?",
                 (hash_session_token(token),))


def require_tenant(
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> dict:
    if not session_token:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthenticated", "message": "Sign in first."},
        )
    with db() as conn:
        row = conn.execute(
            """
            SELECT s.expires_at,
                   u.id AS user_id, u.email,
                   t.id AS tenant_id, t.name AS tenant_name, t.plan
            FROM sessions s
            JOIN users  u ON u.id = s.user_id
            JOIN tenants t ON t.id = u.tenant_id
            WHERE s.token_hash = ?
            """,
            (hash_session_token(session_token),),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=401, detail={
                "error": "unauthenticated", "message": "Session expired."})
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if row["expires_at"] < now:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?",
                         (hash_session_token(session_token),))
            raise HTTPException(status_code=401, detail={
                "error": "unauthenticated", "message": "Session expired."})
    return {
        "id": row["tenant_id"],
        "name": row["tenant_name"],
        "plan": row["plan"],
        "user_id": row["user_id"],
        "email": row["email"],
    }