import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.security import (
    create_session_token,
    get_permitted_house_ids,
    hash_password,
    verify_password,
)


class AuthService:
    """Handles login, session context, password changes, and password reset requests."""

    @staticmethod
    def _sanitize_user(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": int(row["id"]),
            "username": row["username"],
            "name": row["name"],
            "email": row["email"],
            "role": row["role"],
            "is_active": bool(row["is_active"]),
            "is_demo": bool(row["is_demo"]),
            "must_change_password": bool(row["must_change_password"]),
            "created_at": row["created_at"],
        }

    @staticmethod
    def authenticate(db: sqlite3.Connection, identifier: str, password: str) -> Dict[str, Any]:
        """Authenticates a user by username or email and returns user payload + signed token."""
        ident = identifier.strip()
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT *
            FROM users
            WHERE LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?)
            LIMIT 1
            """,
            (ident, ident),
        )
        row = cursor.fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username/email or password.",
            )
        if not row["is_active"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account has been deactivated by an administrator.",
            )

        user_dict = AuthService._sanitize_user(row)
        permitted_ids = get_permitted_house_ids(db, user_dict)
        token = create_session_token(
            user_id=user_dict["id"],
            role=user_dict["role"],
            token_version=int(row["token_version"]),
        )
        return {
            "user": user_dict,
            "permitted_house_ids": permitted_ids,
            "token": token,
        }

    @staticmethod
    def get_session_context(db: sqlite3.Connection, user: Dict[str, Any]) -> Dict[str, Any]:
        """Returns current user profile, permitted houses, and system tariff."""
        permitted_ids = get_permitted_house_ids(db, user)
        houses: List[Dict[str, Any]] = []
        if permitted_ids:
            placeholders = ",".join("?" for _ in permitted_ids)
            cursor = db.cursor()
            cursor.execute(
                f"SELECT id, house_name, house_number, description, device_id FROM houses WHERE id IN ({placeholders}) ORDER BY id ASC",
                permitted_ids,
            )
            houses = [dict(r) for r in cursor.fetchall()]

        cursor = db.cursor()
        cursor.execute("SELECT value FROM system_settings WHERE key = 'tariff_per_kwh'")
        tariff_row = cursor.fetchone()
        tariff = float(tariff_row["value"]) if tariff_row else 8.50

        return {
            "user": {
                "id": user["id"],
                "username": user["username"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
                "is_demo": bool(user["is_demo"]),
                "must_change_password": bool(user["must_change_password"]),
            },
            "permitted_house_ids": permitted_ids,
            "permitted_houses": houses,
            "tariff_per_kwh": tariff,
        }

    @staticmethod
    def change_password(
        db: sqlite3.Connection,
        user_id: int,
        current_password: str,
        new_password: str,
    ) -> str:
        """Updates authenticated user's password and issues a fresh session token."""
        cursor = db.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found.")
        if not verify_password(current_password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        if current_password == new_password:
            raise HTTPException(status_code=400, detail="New password must be different from current password.")

        new_version = int(row["token_version"]) + 1
        cursor.execute(
            """
            UPDATE users
            SET password_hash = ?, must_change_password = 0, token_version = ?
            WHERE id = ?
            """,
            (hash_password(new_password), new_version, user_id),
        )
        db.commit()
        return create_session_token(user_id=user_id, role=row["role"], token_version=new_version)

    @staticmethod
    def submit_forgot_password(db: sqlite3.Connection, identifier: str) -> Dict[str, Any]:
        """Logs a password reset request for admin review without exposing account existence."""
        ident = identifier.strip()
        cursor = db.cursor()
        cursor.execute(
            "SELECT id FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?) LIMIT 1",
            (ident, ident),
        )
        row = cursor.fetchone()
        user_id: Optional[int] = int(row["id"]) if row else None
        cursor.execute(
            """
            INSERT INTO password_reset_requests (user_id, identifier, status, requested_at)
            VALUES (?, ?, 'pending', ?)
            """,
            (user_id, ident, datetime.now().isoformat()),
        )
        db.commit()
        return {
            "status": "accepted",
            "message": (
                "If an account matches that username or email, a password reset request has been logged "
                "for your system administrator. In this demonstration environment, an Admin can reset "
                "passwords immediately from User Management."
            ),
        }
