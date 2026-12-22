import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.core.security import get_permitted_house_ids, verify_house_access
from app.schemas.energy import BillingGenerateRequest
from app.services.energy_service import EnergyService

ESTIMATED_BILL_DISCLAIMER = (
    "Estimated electricity bill calculated strictly as Energy Consumed (kWh) × Configured Tariff (₹/kWh). "
    "Does not include utility fixed demand charges, slab tiers, meter rent, or taxes unless separately configured."
)


class BillingService:
    """Computes and stores house-scoped electricity bills with strict RBAC."""

    @staticmethod
    def get_billing_overview(
        db: sqlite3.Connection,
        user: Dict[str, Any],
        period: str = "current_month",
        house_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        if house_id is not None:
            verify_house_access(db, user, house_id)
            target_ids = [house_id]
        else:
            target_ids = get_permitted_house_ids(db, user)

        cfg = EnergyService.get_settings_map(db)
        tariff = cfg["tariff_per_kwh"]
        start_dt, end_dt, period_label = EnergyService.compute_period_bounds(period)

        if not target_ids:
            return {
                "period": period,
                "period_label": period_label,
                "tariff_per_kwh": tariff,
                "is_estimated": True,
                "disclaimer": ESTIMATED_BILL_DISCLAIMER,
                "houses": [],
                "total_units_kwh": 0.0,
                "total_estimated_amount": 0.0,
                "history": [],
            }

        cursor = db.cursor()
        placeholders = ",".join("?" for _ in target_ids)
        cursor.execute(
            f"SELECT id, house_name, house_number FROM houses WHERE id IN ({placeholders}) ORDER BY id ASC",
            target_ids,
        )
        houses = [dict(r) for r in cursor.fetchall()]

        house_bills: List[Dict[str, Any]] = []
        for h in houses:
            hid = int(h["id"])
            stats = EnergyService.compute_house_period_consumption(db, hid, start_dt, end_dt)
            units = stats["energy_kwh"]
            amount = round(units * tariff, 2)
            house_bills.append({
                "house_id": hid,
                "house_name": h["house_name"],
                "house_number": h["house_number"],
                "billing_period": period_label,
                "units_consumed_kwh": units,
                "rate_per_unit": tariff,
                "estimated_amount": amount,
                "is_estimated": True,
            })

        cursor.execute(
            f"""
            SELECT b.*, h.house_name, h.house_number
            FROM billing b
            JOIN houses h ON h.id = b.house_id
            WHERE b.house_id IN ({placeholders})
            ORDER BY b.created_at DESC, b.id DESC
            LIMIT 50
            """,
            target_ids,
        )
        history = [dict(r) for r in cursor.fetchall()]

        return {
            "period": period,
            "period_label": period_label,
            "tariff_per_kwh": tariff,
            "is_estimated": True,
            "disclaimer": ESTIMATED_BILL_DISCLAIMER,
            "houses": house_bills,
            "total_units_kwh": round(sum(b["units_consumed_kwh"] for b in house_bills), 3),
            "total_estimated_amount": round(sum(b["estimated_amount"] for b in house_bills), 2),
            "history": history,
        }

    @staticmethod
    def generate_billing_records(db: sqlite3.Connection, payload: BillingGenerateRequest) -> Dict[str, Any]:
        cfg = EnergyService.get_settings_map(db)
        tariff = cfg["tariff_per_kwh"]
        start_dt, end_dt, _ = EnergyService.compute_period_bounds(payload.period_scope)
        now_iso = datetime.now().isoformat()

        cursor = db.cursor()
        cursor.execute("SELECT id, house_name FROM houses ORDER BY id ASC")
        houses = [dict(r) for r in cursor.fetchall()]

        created_rows = []
        for h in houses:
            hid = int(h["id"])
            stats = EnergyService.compute_house_period_consumption(db, hid, start_dt, end_dt)
            units = stats["energy_kwh"]
            amount = round(units * tariff, 2)
            cursor.execute(
                """
                INSERT INTO billing (
                    house_id, energy_consumed, tariff, total_amount, billing_period, is_estimated, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (hid, units, tariff, amount, payload.billing_period, payload.status, now_iso),
            )
            created_rows.append({
                "id": cursor.lastrowid,
                "house_id": hid,
                "house_name": h["house_name"],
                "energy_consumed": units,
                "tariff": tariff,
                "total_amount": amount,
                "billing_period": payload.billing_period,
                "status": payload.status,
            })

        db.commit()
        return {"status": "success", "created": created_rows}

    @staticmethod
    def update_bill_status(db: sqlite3.Connection, bill_id: int, status_value: str) -> Dict[str, Any]:
        cursor = db.cursor()
        cursor.execute("UPDATE billing SET status = ? WHERE id = ?", (status_value, bill_id))
        if cursor.rowcount == 0:
            raise ValueError("Billing record not found")
        db.commit()
        return {"status": "success", "bill_id": bill_id, "new_status": status_value}
