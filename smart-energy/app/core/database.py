import math
import sqlite3
from datetime import datetime, timedelta
from typing import Dict

from app.core.config import settings
from app.core.crypto import hash_password


def get_db_connection() -> sqlite3.Connection:
    """Creates and returns a new SQLite connection with Row factory and foreign keys enabled."""
    connection = sqlite3.connect(str(settings.DATABASE_PATH), check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    """Initializes SQLite tables and seeds demo accounts, houses, assignments, and sample telemetry."""
    connection = get_db_connection()
    cursor = connection.cursor()

    # 1. USERS
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'owner', 'tenant')),
            is_active INTEGER NOT NULL DEFAULT 1,
            is_demo INTEGER NOT NULL DEFAULT 0,
            must_change_password INTEGER NOT NULL DEFAULT 0,
            token_version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
    """)

    # 2. HOUSES
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS houses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            house_name TEXT NOT NULL,
            house_number TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL DEFAULT '',
            assigned_owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            device_id TEXT NOT NULL DEFAULT '',
            high_power_threshold_w REAL NOT NULL DEFAULT 2000.0,
            created_at TEXT NOT NULL
        )
    """)

    # 3. HOUSE ASSIGNMENTS
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS house_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            house_id INTEGER NOT NULL REFERENCES houses(id) ON DELETE CASCADE,
            access_permission TEXT NOT NULL CHECK (access_permission IN ('full', 'owner', 'tenant')),
            assigned_at TEXT NOT NULL,
            UNIQUE (user_id, house_id)
        )
    """)

    # 4. ENERGY READINGS (PZEM-004T / ESP32 + Sample Demo)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS energy_readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            house_id INTEGER NOT NULL REFERENCES houses(id) ON DELETE CASCADE,
            voltage REAL NOT NULL,
            current REAL NOT NULL,
            power REAL NOT NULL,
            energy REAL NOT NULL,
            frequency REAL NOT NULL,
            pf REAL NOT NULL,
            cost REAL NOT NULL,
            source TEXT NOT NULL DEFAULT 'sample' CHECK (source IN ('sample', 'esp32')),
            timestamp TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_energy_readings_house_ts
        ON energy_readings (house_id, timestamp DESC, id DESC)
    """)

    # 5. BILLING
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS billing (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            house_id INTEGER NOT NULL REFERENCES houses(id) ON DELETE CASCADE,
            energy_consumed REAL NOT NULL,
            tariff REAL NOT NULL,
            total_amount REAL NOT NULL,
            billing_period TEXT NOT NULL,
            is_estimated INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'estimated',
            created_at TEXT NOT NULL
        )
    """)

    # 6. SYSTEM SETTINGS
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS system_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    # 7. PASSWORD RESET REQUESTS
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS password_reset_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            identifier TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'resolved')),
            requested_at TEXT NOT NULL,
            resolved_at TEXT
        )
    """)

    # Legacy compatibility tables (if used by older report logs/scheduler)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS energy_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            house_id INTEGER NOT NULL,
            voltage REAL NOT NULL,
            current REAL NOT NULL,
            power REAL NOT NULL,
            energy REAL NOT NULL,
            frequency REAL NOT NULL,
            pf REAL NOT NULL,
            cost REAL NOT NULL,
            timestamp TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS total_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            power REAL NOT NULL,
            energy REAL NOT NULL,
            cost REAL NOT NULL,
            timestamp TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS report_emails (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            delivery_id TEXT NOT NULL,
            report_id TEXT NOT NULL,
            period TEXT NOT NULL,
            house_id INTEGER,
            house_name TEXT,
            recipient TEXT NOT NULL,
            cc TEXT,
            tariff REAL NOT NULL,
            energy REAL NOT NULL,
            cost REAL NOT NULL,
            format TEXT NOT NULL,
            status TEXT NOT NULL,
            timestamp TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS scheduler_config (
            id INTEGER PRIMARY KEY,
            enabled INTEGER NOT NULL DEFAULT 1,
            delivery_mode TEXT NOT NULL DEFAULT 'separate',
            recipient_email TEXT NOT NULL DEFAULT 'manager@voltguard.local',
            delivery_day TEXT NOT NULL DEFAULT '1',
            delivery_time TEXT NOT NULL DEFAULT '09:00',
            reporting_period TEXT NOT NULL DEFAULT 'prev_calendar_month',
            format TEXT NOT NULL DEFAULT 'pdf',
            timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
            updated_at TEXT NOT NULL
        )
    """)

    _seed_defaults(cursor)
    connection.commit()
    connection.close()


def _seed_defaults(cursor: sqlite3.Cursor) -> None:
    now = datetime.now()
    now_iso = now.isoformat()

    # Seed default system settings
    default_settings: Dict[str, str] = {
        "tariff_per_kwh": f"{settings.DEFAULT_TARIFF:.2f}",
        "high_power_threshold_w": f"{settings.DEFAULT_HIGH_POWER_THRESHOLD_W:.1f}",
        "alert_voltage_min": f"{settings.DEFAULT_ALERT_VOLTAGE_MIN:.1f}",
        "alert_voltage_max": f"{settings.DEFAULT_ALERT_VOLTAGE_MAX:.1f}",
        "alert_pf_min": f"{settings.DEFAULT_ALERT_PF_MIN:.2f}",
        "esp32_api_key": settings.DEFAULT_ESP32_API_KEY,
    }
    for key, val in default_settings.items():
        cursor.execute(
            "INSERT OR IGNORE INTO system_settings (key, value, updated_at) VALUES (?, ?, ?)",
            (key, val, now_iso),
        )

    # Seed demonstration user accounts
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        demo_users = [
            ("admin", "System Administrator", "admin@voltguard.local", hash_password("Admin123"), "admin", 1, 1, 1, 1, now_iso),
            ("owner", "House Owner", "owner@voltguard.local", hash_password("Owner123"), "owner", 1, 1, 1, 1, now_iso),
            ("tenant1", "Rental Person 1", "tenant1@voltguard.local", hash_password("Tenant123"), "tenant", 1, 1, 1, 1, now_iso),
            ("tenant2", "Rental Person 2", "tenant2@voltguard.local", hash_password("Tenant123"), "tenant", 1, 1, 1, 1, now_iso),
            ("tenant3", "Rental Person 3", "tenant3@voltguard.local", hash_password("Tenant123"), "tenant", 1, 1, 1, 1, now_iso),
        ]
        cursor.executemany(
            """
            INSERT INTO users (
                username, name, email, password_hash, role,
                is_active, is_demo, must_change_password, token_version, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            demo_users,
        )

    # Fetch seeded user IDs
    cursor.execute("SELECT id, username FROM users")
    user_ids = {row["username"]: int(row["id"]) for row in cursor.fetchall()}
    owner_id = user_ids.get("owner")

    # Seed 3 houses
    cursor.execute("SELECT COUNT(*) FROM houses")
    if cursor.fetchone()[0] == 0:
        houses = [
            (1, "House 1 — Main Villa", "H-101", "Primary residence with heavy appliances", owner_id, "ESP32-PZEM-01", 2000.0, now_iso),
            (2, "House 2 — Urban Apartment", "H-102", "2BHK residential unit", owner_id, "ESP32-PZEM-02", 2000.0, now_iso),
            (3, "House 3 — Studio Annex", "H-103", "Compact studio rental unit", None, "ESP32-PZEM-03", 2000.0, now_iso),
        ]
        cursor.executemany(
            """
            INSERT INTO houses (
                id, house_name, house_number, description, assigned_owner_id,
                device_id, high_power_threshold_w, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            houses,
        )

    # Seed RBAC house assignments
    cursor.execute("SELECT COUNT(*) FROM house_assignments")
    if cursor.fetchone()[0] == 0:
        assignments = []
        if "admin" in user_ids:
            for hid in (1, 2, 3):
                assignments.append((user_ids["admin"], hid, "full", now_iso))
        if "owner" in user_ids:
            for hid in (1, 2):
                assignments.append((user_ids["owner"], hid, "owner", now_iso))
        if "tenant1" in user_ids:
            assignments.append((user_ids["tenant1"], 1, "tenant", now_iso))
        if "tenant2" in user_ids:
            assignments.append((user_ids["tenant2"], 2, "tenant", now_iso))
        if "tenant3" in user_ids:
            assignments.append((user_ids["tenant3"], 3, "tenant", now_iso))

        cursor.executemany(
            """
            INSERT INTO house_assignments (user_id, house_id, access_permission, assigned_at)
            VALUES (?, ?, ?, ?)
            """,
            assignments,
        )

    # Seed realistic sample energy readings across 45 days up to now
    cursor.execute("SELECT COUNT(*) FROM energy_readings")
    if cursor.fetchone()[0] == 0:
        _seed_sample_readings(cursor, now, settings.DEFAULT_TARIFF)

    # Seed initial billing records if empty
    cursor.execute("SELECT COUNT(*) FROM billing")
    if cursor.fetchone()[0] == 0:
        _seed_initial_billing(cursor, now, settings.DEFAULT_TARIFF)


def _seed_sample_readings(cursor: sqlite3.Cursor, now: datetime, tariff: float) -> None:
    """Seeds 45 days of realistic PZEM-004T sample telemetry clearly tagged source='sample'."""
    house_profiles = {
        1: {"base_power": 1820.0, "amp": 380.0, "daily_kwh": 14.2, "pf": 0.96, "v_base": 231.5},
        2: {"base_power": 910.0, "amp": 210.0, "daily_kwh": 7.6, "pf": 0.97, "v_base": 230.2},
        3: {"base_power": 340.0, "amp": 95.0, "daily_kwh": 3.1, "pf": 0.98, "v_base": 232.0},
    }

    start_dt = (now - timedelta(days=45)).replace(hour=0, minute=0, second=0, microsecond=0)
    # Build timestamps: daily points from day 0..43, then hourly for last 48h, plus a fresh point 10s ago
    timestamps = []
    for day_offset in range(0, 44):
        day_base = start_dt + timedelta(days=day_offset)
        timestamps.append(day_base.replace(hour=8, minute=0))
        timestamps.append(day_base.replace(hour=20, minute=0))
    for hrs_ago in range(47, 0, -1):
        ts = (now - timedelta(hours=hrs_ago)).replace(minute=0, second=0, microsecond=0)
        if ts > timestamps[-1]:
            timestamps.append(ts)
    # Ensure recent live-looking points in the last 10 minutes
    for mins_ago in (10, 5, 1):
        ts = (now - timedelta(minutes=mins_ago)).replace(second=0, microsecond=0)
        if ts > timestamps[-1]:
            timestamps.append(ts)

    rows = []
    for house_id, prof in house_profiles.items():
        cum_energy = 0.0
        prev_ts = start_dt
        for idx, ts in enumerate(timestamps):
            elapsed_hours = max(0.05, (ts - prev_ts).total_seconds() / 3600.0)
            prev_ts = ts

            wave = math.sin((idx + house_id * 2.1) * 0.65)
            # Make latest House 1 reading realistically spike above 2000W to show high-consumption alert
            if house_id == 1 and idx == len(timestamps) - 1:
                power = 2185.0
            elif house_id == 2 and idx == len(timestamps) - 1:
                power = 945.0
            elif house_id == 3 and idx == len(timestamps) - 1:
                power = 342.0
            else:
                power = round(max(80.0, prof["base_power"] + prof["amp"] * wave), 1)

            voltage = round(prof["v_base"] + 2.2 * math.cos((idx + house_id) * 0.4), 1)
            pf = round(min(0.99, max(0.89, prof["pf"] + 0.02 * math.sin(idx * 0.3))), 2)
            current = round(power / (voltage * pf), 2)
            frequency = round(50.0 + 0.06 * math.sin(idx * 0.5), 2)

            # Scale energy progression consistently with profile's daily_kwh
            avg_daily_power = (prof["daily_kwh"] * 1000.0) / 24.0
            step_kwh = (avg_daily_power * (0.85 + 0.25 * (power / prof["base_power"])) * elapsed_hours) / 1000.0
            cum_energy = round(cum_energy + step_kwh, 3)
            cost = round(cum_energy * tariff, 2)

            rows.append((
                house_id,
                voltage,
                current,
                power,
                cum_energy,
                frequency,
                pf,
                cost,
                "sample",
                ts.isoformat(),
            ))

    cursor.executemany(
        """
        INSERT INTO energy_readings (
            house_id, voltage, current, power, energy, frequency, pf, cost, source, timestamp
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _seed_initial_billing(cursor: sqlite3.Cursor, now: datetime, tariff: float) -> None:
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    prev_month_end = month_start - timedelta(seconds=1)
    prev_month_start = prev_month_end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    current_label = now.strftime("%B %Y")
    prev_label = prev_month_start.strftime("%B %Y")
    now_iso = now.isoformat()

    cursor.execute("SELECT id FROM houses ORDER BY id ASC")
    house_ids = [int(r["id"]) for r in cursor.fetchall()]

    billing_rows = []
    for hid in house_ids:
        # Previous month consumption
        cursor.execute(
            """
            SELECT MIN(energy) AS min_e, MAX(energy) AS max_e
            FROM energy_readings
            WHERE house_id = ? AND timestamp >= ? AND timestamp <= ?
            """,
            (hid, prev_month_start.isoformat(), prev_month_end.isoformat()),
        )
        prev_row = cursor.fetchone()
        prev_units = round(max(0.0, (prev_row["max_e"] or 0.0) - (prev_row["min_e"] or 0.0)), 3)
        billing_rows.append((
            hid,
            prev_units,
            tariff,
            round(prev_units * tariff, 2),
            prev_label,
            1,
            "generated",
            now_iso,
        ))

        # Current month-to-date consumption (delta from baseline prior to month start)
        cursor.execute(
            "SELECT energy FROM energy_readings WHERE house_id = ? AND timestamp < ? ORDER BY timestamp DESC LIMIT 1",
            (hid, month_start.isoformat()),
        )
        baseline_row = cursor.fetchone()
        baseline_e = float(baseline_row["energy"]) if baseline_row else 0.0

        cursor.execute(
            "SELECT energy FROM energy_readings WHERE house_id = ? ORDER BY timestamp DESC LIMIT 1",
            (hid,),
        )
        latest_row = cursor.fetchone()
        latest_e = float(latest_row["energy"]) if latest_row else baseline_e
        cur_units = round(max(0.0, latest_e - baseline_e), 3)

        billing_rows.append((
            hid,
            cur_units,
            tariff,
            round(cur_units * tariff, 2),
            current_label,
            1,
            "estimated",
            now_iso,
        ))

    cursor.executemany(
        """
        INSERT INTO billing (
            house_id, energy_consumed, tariff, total_amount, billing_period, is_estimated, status, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        billing_rows,
    )
