import sqlite3
from datetime import datetime
from typing import Any, Dict, List

from fastapi import HTTPException, status

from app.core.security import hash_password
from app.schemas.admin import (
    HouseAssignmentUpdateRequest,
    HouseUpdateRequest,
    SystemSettingsUpdateRequest,
    UserCreateRequest,
    UserUpdateRequest,
)
from app.services.energy_service import EnergyService


class AdminService:
    """Admin-only service for user management, house assignments, and tariff/system settings."""

    @staticmethod
    def list_users(db: sqlite3.Connection) -> List[Dict[str, Any]]:
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT id, username, name, email, role, is_active, is_demo, must_change_password, created_at
            FROM users
            ORDER BY id ASC
            """
        )
        users = [dict(r) for r in cursor.fetchall()]

        for u in users:
            u["is_active"] = bool(u["is_active"])
            u["is_demo"] = bool(u["is_demo"])
            u["must_change_password"] = bool(u["must_change_password"])
            if u["role"] == "admin":
                cursor.execute("SELECT id, house_name, house_number FROM houses ORDER BY id ASC")
            else:
                cursor.execute(
                    """
                    SELECT DISTINCT h.id, h.house_name, h.house_number
                    FROM houses h
                    LEFT JOIN house_assignments ha ON ha.house_id = h.id AND ha.user_id = ?
                    WHERE ha.user_id IS NOT NULL OR (? = 'owner' AND h.assigned_owner_id = ?)
                    ORDER BY h.id ASC
                    """,
                    (u["id"], u["role"], u["id"]),
                )
            assigned = [dict(r) for r in cursor.fetchall()]
            u["assigned_house_ids"] = [int(a["id"]) for a in assigned]
            u["assigned_houses"] = assigned

        return users

    @staticmethod
    def create_user(db: sqlite3.Connection, payload: UserCreateRequest) -> Dict[str, Any]:
        cursor = db.cursor()
        now_iso = datetime.now().isoformat()

        cursor.execute(
            "SELECT id FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?)",
            (payload.username.strip(), payload.email.strip()),
        )
        if cursor.fetchone():
            raise HTTPException(status_code=409, detail="Username or email already exists.")

        cursor.execute(
            """
            INSERT INTO users (
                username, name, email, password_hash, role, is_active, is_demo, must_change_password, token_version, created_at
            )
            VALUES (?, ?, ?, ?, ?, 1, 0, 0, 1, ?)
            """,
            (
                payload.username.strip(),
                payload.name.strip(),
                payload.email.strip(),
                hash_password(payload.password),
                payload.role,
                now_iso,
            ),
        )
        user_id = cursor.lastrowid

        perm = "full" if payload.role == "admin" else ("owner" if payload.role == "owner" else "tenant")
        house_ids = payload.house_ids
        if payload.role == "admin" and not house_ids:
            cursor.execute("SELECT id FROM houses")
            house_ids = [int(r["id"]) for r in cursor.fetchall()]

        for hid in house_ids:
            cursor.execute("SELECT id FROM houses WHERE id = ?", (hid,))
            if not cursor.fetchone():
                continue
            cursor.execute(
                """
                INSERT OR REPLACE INTO house_assignments (user_id, house_id, access_permission, assigned_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, hid, perm, now_iso),
            )
            if payload.role == "owner":
                cursor.execute("UPDATE houses SET assigned_owner_id = ? WHERE id = ?", (user_id, hid))

        db.commit()
        return {"status": "success", "user_id": user_id}

    @staticmethod
    def update_user(
        db: sqlite3.Connection,
        user_id: int,
        payload: UserUpdateRequest,
        acting_admin_id: int,
    ) -> Dict[str, Any]:
        cursor = db.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        existing = cursor.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="User not found.")

        if existing["role"] == "admin":
            will_lose_admin = (payload.role is not None and payload.role != "admin") or (payload.is_active is False)
            if will_lose_admin:
                cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1")
                if int(cursor.fetchone()[0]) <= 1:
                    raise HTTPException(
                        status_code=400,
                        detail="Cannot deactivate or demote the last active administrator.",
                    )
            if user_id == acting_admin_id and payload.is_active is False:
                raise HTTPException(status_code=400, detail="You cannot deactivate your own active session.")

        new_name = payload.name.strip() if payload.name is not None else existing["name"]
        new_email = payload.email.strip() if payload.email is not None else existing["email"]
        new_role = payload.role if payload.role is not None else existing["role"]
        new_active = (1 if payload.is_active else 0) if payload.is_active is not None else existing["is_active"]
        new_version = int(existing["token_version"]) + (1 if new_role != existing["role"] or not new_active else 0)

        try:
            cursor.execute(
                """
                UPDATE users
                SET name = ?, email = ?, role = ?, is_active = ?, token_version = ?
                WHERE id = ?
                """,
                (new_name, new_email, new_role, new_active, new_version, user_id),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Email already belongs to another user.") from exc

        if new_role != existing["role"]:
            new_perm = "full" if new_role == "admin" else ("owner" if new_role == "owner" else "tenant")
            cursor.execute(
                "UPDATE house_assignments SET access_permission = ? WHERE user_id = ?",
                (new_perm, user_id),
            )

        db.commit()
        return {"status": "success", "user_id": user_id}

    @staticmethod
    def admin_reset_password(db: sqlite3.Connection, user_id: int, new_password: str) -> Dict[str, Any]:
        cursor = db.cursor()
        cursor.execute("SELECT id, token_version FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found.")

        now_iso = datetime.now().isoformat()
        cursor.execute(
            """
            UPDATE users
            SET password_hash = ?, must_change_password = 0, token_version = ?
            WHERE id = ?
            """,
            (hash_password(new_password), int(row["token_version"]) + 1, user_id),
        )
        cursor.execute(
            """
            UPDATE password_reset_requests
            SET status = 'resolved', resolved_at = ?
            WHERE user_id = ? AND status = 'pending'
            """,
            (now_iso, user_id),
        )
        db.commit()
        return {"status": "success", "message": "Password updated and active sessions invalidated."}

    @staticmethod
    def delete_user(db: sqlite3.Connection, user_id: int, acting_admin_id: int) -> Dict[str, Any]:
        if user_id == acting_admin_id:
            raise HTTPException(status_code=400, detail="You cannot delete your own active admin account.")
        cursor = db.cursor()
        cursor.execute("SELECT role FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found.")
        if row["role"] == "admin":
            cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1")
            if int(cursor.fetchone()[0]) <= 1:
                raise HTTPException(status_code=400, detail="Cannot delete the last active administrator.")

        cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
        db.commit()
        return {"status": "success", "deleted_user_id": user_id}

    @staticmethod
    def list_password_resets(db: sqlite3.Connection) -> List[Dict[str, Any]]:
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT prr.*, u.username, u.name, u.email, u.role
            FROM password_reset_requests prr
            LEFT JOIN users u ON u.id = prr.user_id
            ORDER BY prr.id DESC
            LIMIT 50
            """
        )
        return [dict(r) for r in cursor.fetchall()]

    @staticmethod
    def list_houses_with_assignments(db: sqlite3.Connection) -> List[Dict[str, Any]]:
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT h.*, u.name AS owner_name, u.username AS owner_username
            FROM houses h
            LEFT JOIN users u ON u.id = h.assigned_owner_id
            ORDER BY h.id ASC
            """
        )
        houses = [dict(r) for r in cursor.fetchall()]
        for h in houses:
            cursor.execute(
                """
                SELECT u.id, u.username, u.name, u.email, u.role, ha.access_permission
                FROM house_assignments ha
                JOIN users u ON u.id = ha.user_id
                WHERE ha.house_id = ?
                ORDER BY u.role ASC, u.id ASC
                """,
                (h["id"],),
            )
            assigned = [dict(r) for r in cursor.fetchall()]
            h["assigned_users"] = assigned
            h["assigned_tenant_ids"] = [int(a["id"]) for a in assigned if a["role"] == "tenant"]
        return houses

    @staticmethod
    def update_house(db: sqlite3.Connection, house_id: int, payload: HouseUpdateRequest) -> Dict[str, Any]:
        cursor = db.cursor()
        cursor.execute("SELECT * FROM houses WHERE id = ?", (house_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="House not found.")
        cursor.execute(
            """
            UPDATE houses
            SET house_name = ?, house_number = ?, description = ?, device_id = ?, high_power_threshold_w = ?
            WHERE id = ?
            """,
            (
                payload.house_name.strip() if payload.house_name is not None else row["house_name"],
                payload.house_number.strip() if payload.house_number is not None else row["house_number"],
                payload.description.strip() if payload.description is not None else row["description"],
                payload.device_id.strip() if payload.device_id is not None else row["device_id"],
                payload.high_power_threshold_w if payload.high_power_threshold_w is not None else row["high_power_threshold_w"],
                house_id,
            ),
        )
        db.commit()
        return {"status": "success", "house_id": house_id}

    @staticmethod
    def update_house_assignments(
        db: sqlite3.Connection,
        house_id: int,
        payload: HouseAssignmentUpdateRequest,
    ) -> Dict[str, Any]:
        cursor = db.cursor()
        cursor.execute("SELECT id FROM houses WHERE id = ?", (house_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="House not found.")

        now_iso = datetime.now().isoformat()

        if payload.owner_id is not None:
            cursor.execute("SELECT id, role FROM users WHERE id = ?", (payload.owner_id,))
            owner_row = cursor.fetchone()
            if not owner_row or owner_row["role"] != "owner":
                raise HTTPException(status_code=400, detail="Assigned owner must be a valid user with role 'owner'.")

        # Update owner FK on houses table
        cursor.execute("UPDATE houses SET assigned_owner_id = ? WHERE id = ?", (payload.owner_id, house_id))

        # Remove old owner & tenant assignments for this house (keep admin assignments intact)
        cursor.execute(
            """
            DELETE FROM house_assignments
            WHERE house_id = ? AND access_permission IN ('owner', 'tenant')
            """,
            (house_id,),
        )

        if payload.owner_id is not None:
            cursor.execute(
                """
                INSERT OR REPLACE INTO house_assignments (user_id, house_id, access_permission, assigned_at)
                VALUES (?, ?, 'owner', ?)
                """,
                (payload.owner_id, house_id, now_iso),
            )

        for tid in payload.tenant_ids:
            cursor.execute("SELECT id, role FROM users WHERE id = ?", (tid,))
            t_row = cursor.fetchone()
            if not t_row or t_row["role"] != "tenant":
                raise HTTPException(status_code=400, detail=f"User {tid} is not a valid tenant account.")
            cursor.execute(
                """
                INSERT OR REPLACE INTO house_assignments (user_id, house_id, access_permission, assigned_at)
                VALUES (?, ?, 'tenant', ?)
                """,
                (tid, house_id, now_iso),
            )

        db.commit()
        return {"status": "success", "house_id": house_id, "owner_id": payload.owner_id, "tenant_ids": payload.tenant_ids}

    @staticmethod
    def update_settings(db: sqlite3.Connection, payload: SystemSettingsUpdateRequest) -> Dict[str, Any]:
        now_iso = datetime.now().isoformat()
        updates = {}
        if payload.tariff_per_kwh is not None:
            updates["tariff_per_kwh"] = f"{payload.tariff_per_kwh:.2f}"
        if payload.high_power_threshold_w is not None:
            updates["high_power_threshold_w"] = f"{payload.high_power_threshold_w:.1f}"
        if payload.alert_voltage_min is not None:
            updates["alert_voltage_min"] = f"{payload.alert_voltage_min:.1f}"
        if payload.alert_voltage_max is not None:
            updates["alert_voltage_max"] = f"{payload.alert_voltage_max:.1f}"
        if payload.alert_pf_min is not None:
            updates["alert_pf_min"] = f"{payload.alert_pf_min:.2f}"
        if payload.esp32_api_key is not None:
            updates["esp32_api_key"] = payload.esp32_api_key.strip()

        cursor = db.cursor()
        for k, v in updates.items():
            cursor.execute(
                "INSERT OR REPLACE INTO system_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (k, v, now_iso),
            )
        if payload.high_power_threshold_w is not None:
            cursor.execute(
                "UPDATE houses SET high_power_threshold_w = ?",
                (payload.high_power_threshold_w,),
            )
        db.commit()
        return EnergyService.get_settings_map(db)
