import hmac
import sqlite3
from typing import Any, Dict, List, Optional

from fastapi import Depends, HTTPException, Request, status

from app.api.deps import get_db
from app.core.config import settings
from app.core.crypto import (
    create_session_token,
    decode_session_token,
    hash_password,
    verify_password,
)

VALID_ROLES = ("admin", "owner", "tenant")

__all__ = [
    "VALID_ROLES",
    "hash_password",
    "verify_password",
    "create_session_token",
    "decode_session_token",
    "get_current_user",
    "require_admin",
    "get_permitted_house_ids",
    "verify_house_access",
    "verify_esp32_or_admin",
]


def _extract_token(request: Request) -> Optional[str]:
    cookie_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


def get_current_user(
    request: Request,
    db: sqlite3.Connection = Depends(get_db),
) -> Dict[str, Any]:
    """FastAPI dependency returning the authenticated user from cookie/Bearer token."""
    token = _extract_token(request)
    payload = decode_session_token(token) if token else None
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
        )

    cursor = db.cursor()
    cursor.execute(
        """
        SELECT id, username, name, email, role, is_active, is_demo, must_change_password, token_version, created_at
        FROM users
        WHERE id = ?
        """,
        (payload.get("uid"),),
    )
    row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session user.")

    user = dict(row)
    if not user["is_active"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is disabled.")
    if int(user["token_version"]) != int(payload.get("ver", -1)) or user["role"] != payload.get("role"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please log in again.")
    return user


def require_admin(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Dependency enforcing Admin role."""
    if user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    return user


def get_permitted_house_ids(db: sqlite3.Connection, user: Dict[str, Any]) -> List[int]:
    """Returns ordered house IDs the user is authorized to access."""
    cursor = db.cursor()
    if user["role"] == "admin":
        cursor.execute("SELECT id FROM houses ORDER BY id ASC")
        return [int(r["id"]) for r in cursor.fetchall()]

    cursor.execute(
        """
        SELECT DISTINCT h.id
        FROM houses h
        LEFT JOIN house_assignments ha
            ON ha.house_id = h.id AND ha.user_id = ?
        WHERE ha.user_id IS NOT NULL
           OR ( ? = 'owner' AND h.assigned_owner_id = ? )
        ORDER BY h.id ASC
        """,
        (user["id"], user["role"], user["id"]),
    )
    return [int(r["id"]) for r in cursor.fetchall()]


def verify_house_access(db: sqlite3.Connection, user: Dict[str, Any], house_id: int) -> None:
    """Enforces house-level RBAC on the backend, raising 403 for unauthorized house IDs."""
    permitted_ids = get_permitted_house_ids(db, user)
    if house_id not in permitted_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: you are not authorized to access House {house_id}.",
        )


def verify_esp32_or_admin(
    request: Request,
    db: sqlite3.Connection = Depends(get_db),
) -> str:
    """Allows ESP32 hardware via X-API-Key header or an authenticated Admin session."""
    api_key = request.headers.get("X-API-Key") or request.headers.get("X-Device-Key")
    if api_key:
        cursor = db.cursor()
        cursor.execute("SELECT value FROM system_settings WHERE key = 'esp32_api_key'")
        row = cursor.fetchone()
        expected_key = row["value"] if row else settings.DEFAULT_ESP32_API_KEY
        if hmac.compare_digest(api_key, expected_key):
            return "esp32"
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid ESP32 API key.")

    user = get_current_user(request, db)
    if user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only ESP32 hardware devices or administrators can ingest telemetry.",
        )
    return "esp32"
