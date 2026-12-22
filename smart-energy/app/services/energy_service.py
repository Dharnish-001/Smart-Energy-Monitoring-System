import random
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import settings
from app.core.security import get_permitted_house_ids, verify_house_access
from app.schemas.energy import EnergyData, TelemetrySyncPayload, TotalData


class EnergyService:
    """Service handling telemetry ingestion, RBAC-scoped dashboard queries, and analytics."""

    @staticmethod
    def get_settings_map(db: sqlite3.Connection) -> Dict[str, Any]:
        cursor = db.cursor()
        cursor.execute("SELECT key, value FROM system_settings")
        raw = {r["key"]: r["value"] for r in cursor.fetchall()}
        return {
            "tariff_per_kwh": float(raw.get("tariff_per_kwh", settings.DEFAULT_TARIFF)),
            "high_power_threshold_w": float(raw.get("high_power_threshold_w", settings.DEFAULT_HIGH_POWER_THRESHOLD_W)),
            "alert_voltage_min": float(raw.get("alert_voltage_min", settings.DEFAULT_ALERT_VOLTAGE_MIN)),
            "alert_voltage_max": float(raw.get("alert_voltage_max", settings.DEFAULT_ALERT_VOLTAGE_MAX)),
            "alert_pf_min": float(raw.get("alert_pf_min", settings.DEFAULT_ALERT_PF_MIN)),
            "esp32_api_key": raw.get("esp32_api_key", settings.DEFAULT_ESP32_API_KEY),
        }

    @staticmethod
    def compute_period_bounds(period: str, now: Optional[datetime] = None) -> Tuple[datetime, datetime, str]:
        ref = now or datetime.now()
        if period == "daily":
            start = ref.replace(hour=0, minute=0, second=0, microsecond=0)
            return start, ref, ref.strftime("Today (%d %b %Y)")
        if period == "weekly":
            start = (ref - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
            return start, ref, "Last 7 Days"
        if period == "previous_month":
            cur_month_start = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            prev_end = cur_month_start - timedelta(seconds=1)
            prev_start = prev_end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            return prev_start, prev_end, prev_start.strftime("%B %Y")
        # Default: current_month / monthly
        start = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return start, ref, ref.strftime("%B %Y")

    @staticmethod
    def compute_house_period_consumption(
        db: sqlite3.Connection,
        house_id: int,
        start_dt: datetime,
        end_dt: datetime,
    ) -> Dict[str, Any]:
        """Computes kWh consumed and electrical averages for one house within [start_dt, end_dt]."""
        cursor = db.cursor()
        start_iso = start_dt.isoformat()
        end_iso = end_dt.isoformat()

        cursor.execute(
            """
            SELECT energy FROM energy_readings
            WHERE house_id = ? AND timestamp < ?
            ORDER BY timestamp DESC, id DESC LIMIT 1
            """,
            (house_id, start_iso),
        )
        baseline_row = cursor.fetchone()

        cursor.execute(
            """
            SELECT
                COUNT(*) AS cnt,
                MIN(energy) AS min_e,
                MAX(energy) AS max_e,
                AVG(power) AS avg_power,
                MAX(power) AS peak_power,
                AVG(voltage) AS avg_voltage,
                AVG(pf) AS avg_pf
            FROM energy_readings
            WHERE house_id = ? AND timestamp >= ? AND timestamp <= ?
            """,
            (house_id, start_iso, end_iso),
        )
        agg = cursor.fetchone()
        cnt = int(agg["cnt"] or 0)

        if cnt == 0:
            consumed_kwh = 0.0
        elif baseline_row is not None:
            consumed_kwh = round(max(0.0, float(agg["max_e"]) - float(baseline_row["energy"])), 3)
        elif cnt == 1:
            consumed_kwh = round(float(agg["max_e"] or 0.0), 3)
        else:
            consumed_kwh = round(max(0.0, float(agg["max_e"]) - float(agg["min_e"])), 3)

        return {
            "reading_count": cnt,
            "energy_kwh": consumed_kwh,
            "avg_power_w": round(float(agg["avg_power"] or 0.0), 1),
            "peak_power_w": round(float(agg["peak_power"] or 0.0), 1),
            "avg_voltage_v": round(float(agg["avg_voltage"] or 0.0), 1),
            "avg_pf": round(float(agg["avg_pf"] or 0.0), 2),
        }

    @staticmethod
    def _evaluate_house_status(
        house_row: Dict[str, Any],
        latest: Optional[Dict[str, Any]],
        cfg: Dict[str, Any],
    ) -> Dict[str, Any]:
        threshold_w = float(house_row.get("high_power_threshold_w") or cfg["high_power_threshold_w"])
        if not latest:
            return {
                "connection_status": "offline",
                "connection_label": "No Telemetry",
                "alert_status": "offline",
                "alerts": ["Waiting for first meter reading"],
                "data_source": "none",
                "data_source_label": "No Readings Yet",
            }

        ts = datetime.fromisoformat(latest["timestamp"])
        age_minutes = max(0.0, (datetime.now() - ts).total_seconds() / 60.0)
        is_online = age_minutes <= settings.CONNECTION_ONLINE_MINUTES
        conn_status = "online" if is_online else "stale"
        conn_label = "Connected" if is_online else f"Last seen {int(age_minutes)}m ago"

        alerts: List[str] = []
        if float(latest["power"]) > threshold_w:
            alerts.append(f"High power demand ({latest['power']:.0f} W > {threshold_w:.0f} W threshold)")
        if float(latest["voltage"]) < cfg["alert_voltage_min"] or float(latest["voltage"]) > cfg["alert_voltage_max"]:
            alerts.append(f"Voltage out of nominal band ({latest['voltage']:.1f} V)")
        if float(latest["pf"]) < cfg["alert_pf_min"]:
            alerts.append(f"Low power factor ({latest['pf']:.2f} < {cfg['alert_pf_min']:.2f})")

        source = latest.get("source", "sample")
        source_label = "Live ESP32 Hardware" if source == "esp32" else "Sample Demo Reading (ESP32 Ready)"
        return {
            "connection_status": conn_status,
            "connection_label": conn_label,
            "alert_status": "alert" if alerts else "normal",
            "alerts": alerts,
            "data_source": source,
            "data_source_label": source_label,
        }

    @staticmethod
    def record_house_energy(
        db: sqlite3.Connection,
        house_id: int,
        data: EnergyData,
        source: str = "esp32",
    ) -> Tuple[int, str, float]:
        """Inserts a new telemetry reading for a specific house."""
        cfg = EnergyService.get_settings_map(db)
        tariff = cfg["tariff_per_kwh"]
        timestamp = datetime.now().isoformat()
        computed_cost = data.cost if data.cost is not None else round(data.energy * tariff, 2)

        cursor = db.cursor()
        cursor.execute("SELECT id FROM houses WHERE id = ?", (house_id,))
        if not cursor.fetchone():
            raise ValueError(f"House {house_id} does not exist")

        cursor.execute(
            """
            INSERT INTO energy_readings (
                house_id, voltage, current, power, energy, frequency, pf, cost, source, timestamp
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                house_id,
                round(data.voltage, 2),
                round(data.current, 3),
                round(data.power, 2),
                round(data.energy, 3),
                round(data.frequency, 2),
                round(data.pf, 3),
                round(computed_cost, 2),
                source,
                timestamp,
            ),
        )
        record_id = cursor.lastrowid
        db.commit()
        return record_id, timestamp, computed_cost

    @staticmethod
    def sync_telemetry_batch(
        db: sqlite3.Connection,
        payload: TelemetrySyncPayload,
        source: str = "esp32",
    ) -> Tuple[List[int], str]:
        """Atomically inserts batch telemetry for multiple houses."""
        cfg = EnergyService.get_settings_map(db)
        tariff = cfg["tariff_per_kwh"]
        timestamp = datetime.now().isoformat()
        cursor = db.cursor()
        saved_houses: List[int] = []

        for item in payload.houses:
            cursor.execute("SELECT id FROM houses WHERE id = ?", (item.house_id,))
            if not cursor.fetchone():
                continue
            computed_cost = item.cost if item.cost is not None else round(item.energy * tariff, 2)
            cursor.execute(
                """
                INSERT INTO energy_readings (
                    house_id, voltage, current, power, energy, frequency, pf, cost, source, timestamp
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.house_id,
                    round(item.voltage, 2),
                    round(item.current, 3),
                    round(item.power, 2),
                    round(item.energy, 3),
                    round(item.frequency, 2),
                    round(item.pf, 3),
                    round(computed_cost, 2),
                    source,
                    timestamp,
                ),
            )
            saved_houses.append(item.house_id)

        if payload.total:
            total_cost = payload.total.cost if payload.total.cost is not None else round(payload.total.energy * tariff, 2)
            cursor.execute(
                "INSERT INTO total_data (power, energy, cost, timestamp) VALUES (?, ?, ?, ?)",
                (payload.total.power, payload.total.energy, total_cost, timestamp),
            )

        db.commit()
        return saved_houses, timestamp

    @staticmethod
    def record_total_energy(db: sqlite3.Connection, data: TotalData) -> Tuple[int, str, float]:
        cfg = EnergyService.get_settings_map(db)
        timestamp = datetime.now().isoformat()
        computed_cost = data.cost if data.cost is not None else round(data.energy * cfg["tariff_per_kwh"], 2)
        cursor = db.cursor()
        cursor.execute(
            "INSERT INTO total_data (power, energy, cost, timestamp) VALUES (?, ?, ?, ?)",
            (data.power, data.energy, computed_cost, timestamp),
        )
        db.commit()
        return cursor.lastrowid, timestamp, computed_cost

    @staticmethod
    def get_dashboard_summary(db: sqlite3.Connection, user: Dict[str, Any]) -> Dict[str, Any]:
        """Returns dashboard telemetry strictly scoped to the user's permitted houses."""
        cfg = EnergyService.get_settings_map(db)
        tariff = cfg["tariff_per_kwh"]
        permitted_ids = get_permitted_house_ids(db, user)

        if not permitted_ids:
            return {
                "tariff_per_kwh": tariff,
                "high_power_threshold_w": cfg["high_power_threshold_w"],
                "data_source": "none",
                "data_source_label": "No Permitted Houses",
                "houses": [],
                "totals": {
                    "house_count": 0,
                    "total_power_w": 0.0,
                    "daily_energy_kwh": 0.0,
                    "weekly_energy_kwh": 0.0,
                    "monthly_energy_kwh": 0.0,
                    "cumulative_energy_kwh": 0.0,
                    "estimated_monthly_bill": 0.0,
                    "estimated_cumulative_bill": 0.0,
                    "online_count": 0,
                    "alert_count": 0,
                },
            }

        now = datetime.now()
        d_start, d_end, _ = EnergyService.compute_period_bounds("daily", now)
        w_start, w_end, _ = EnergyService.compute_period_bounds("weekly", now)
        m_start, m_end, _ = EnergyService.compute_period_bounds("current_month", now)

        cursor = db.cursor()
        placeholders = ",".join("?" for _ in permitted_ids)
        cursor.execute(
            f"""
            SELECT h.*, u.name AS owner_name, u.username AS owner_username
            FROM houses h
            LEFT JOIN users u ON u.id = h.assigned_owner_id
            WHERE h.id IN ({placeholders})
            ORDER BY h.id ASC
            """,
            permitted_ids,
        )
        house_rows = [dict(r) for r in cursor.fetchall()]

        enriched_houses: List[Dict[str, Any]] = []
        sources_seen = set()

        for h in house_rows:
            hid = int(h["id"])
            cursor.execute(
                """
                SELECT * FROM energy_readings
                WHERE house_id = ?
                ORDER BY timestamp DESC, id DESC LIMIT 1
                """,
                (hid,),
            )
            latest_row = cursor.fetchone()
            latest = dict(latest_row) if latest_row else None

            daily = EnergyService.compute_house_period_consumption(db, hid, d_start, d_end)
            weekly = EnergyService.compute_house_period_consumption(db, hid, w_start, w_end)
            monthly = EnergyService.compute_house_period_consumption(db, hid, m_start, m_end)

            status_info = EnergyService._evaluate_house_status(h, latest, cfg)
            if status_info["data_source"] != "none":
                sources_seen.add(status_info["data_source"])

            # Fetch assigned tenant names (only visible to admin/owner, or own name for tenant)
            tenant_names: List[str] = []
            if user["role"] in ("admin", "owner"):
                cursor.execute(
                    """
                    SELECT u.name, u.username
                    FROM house_assignments ha
                    JOIN users u ON u.id = ha.user_id
                    WHERE ha.house_id = ? AND u.role = 'tenant'
                    ORDER BY u.id ASC
                    """,
                    (hid,),
                )
                tenant_names = [r["name"] for r in cursor.fetchall()]

            cum_energy = float(latest["energy"]) if latest else 0.0
            monthly_bill = round(monthly["energy_kwh"] * tariff, 2)
            cum_bill = round(cum_energy * tariff, 2)

            enriched_houses.append({
                "id": hid,
                "house_name": h["house_name"],
                "house_number": h["house_number"],
                "description": h["description"],
                "device_id": h["device_id"],
                "high_power_threshold_w": float(h["high_power_threshold_w"] or cfg["high_power_threshold_w"]),
                "owner_name": h["owner_name"],
                "tenant_names": tenant_names,
                "latest": {
                    "voltage": float(latest["voltage"]) if latest else 0.0,
                    "current": float(latest["current"]) if latest else 0.0,
                    "power": float(latest["power"]) if latest else 0.0,
                    "energy": cum_energy,
                    "frequency": float(latest["frequency"]) if latest else 0.0,
                    "pf": float(latest["pf"]) if latest else 0.0,
                    "estimated_cumulative_bill": cum_bill,
                    "source": latest["source"] if latest else "none",
                    "timestamp": latest["timestamp"] if latest else None,
                },
                "stats": {
                    "daily_kwh": daily["energy_kwh"],
                    "daily_bill": round(daily["energy_kwh"] * tariff, 2),
                    "weekly_kwh": weekly["energy_kwh"],
                    "weekly_bill": round(weekly["energy_kwh"] * tariff, 2),
                    "monthly_kwh": monthly["energy_kwh"],
                    "monthly_bill": monthly_bill,
                    "avg_power_w": daily["avg_power_w"],
                    "peak_power_w": daily["peak_power_w"],
                },
                **status_info,
            })

        if "esp32" in sources_seen and "sample" in sources_seen:
            overall_source = "mixed"
            overall_source_label = "Mixed Live ESP32 & Sample Demo Readings"
        elif "esp32" in sources_seen:
            overall_source = "esp32"
            overall_source_label = "Live ESP32 Hardware Telemetry"
        elif "sample" in sources_seen:
            overall_source = "sample"
            overall_source_label = "Sample Demo Readings (ESP32 Hardware Ready)"
        else:
            overall_source = "none"
            overall_source_label = "No Telemetry Recorded"

        totals = {
            "house_count": len(enriched_houses),
            "total_power_w": round(sum(h["latest"]["power"] for h in enriched_houses), 1),
            "daily_energy_kwh": round(sum(h["stats"]["daily_kwh"] for h in enriched_houses), 3),
            "weekly_energy_kwh": round(sum(h["stats"]["weekly_kwh"] for h in enriched_houses), 3),
            "monthly_energy_kwh": round(sum(h["stats"]["monthly_kwh"] for h in enriched_houses), 3),
            "cumulative_energy_kwh": round(sum(h["latest"]["energy"] for h in enriched_houses), 3),
            "estimated_monthly_bill": round(sum(h["stats"]["monthly_bill"] for h in enriched_houses), 2),
            "estimated_cumulative_bill": round(sum(h["latest"]["estimated_cumulative_bill"] for h in enriched_houses), 2),
            "online_count": sum(1 for h in enriched_houses if h["connection_status"] == "online"),
            "alert_count": sum(1 for h in enriched_houses if h["alert_status"] == "alert"),
        }

        return {
            "tariff_per_kwh": tariff,
            "high_power_threshold_w": cfg["high_power_threshold_w"],
            "alert_voltage_min": cfg["alert_voltage_min"],
            "alert_voltage_max": cfg["alert_voltage_max"],
            "alert_pf_min": cfg["alert_pf_min"],
            "data_source": overall_source,
            "data_source_label": overall_source_label,
            "houses": enriched_houses,
            "totals": totals,
        }

    @staticmethod
    def get_house_detail(db: sqlite3.Connection, user: Dict[str, Any], house_id: int) -> Dict[str, Any]:
        verify_house_access(db, user, house_id)
        summary = EnergyService.get_dashboard_summary(db, user)
        for house in summary["houses"]:
            if house["id"] == house_id:
                return {
                    "house": house,
                    "tariff_per_kwh": summary["tariff_per_kwh"],
                    "readings": EnergyService.get_house_history(db, house_id, limit=50),
                }
        raise ValueError(f"House {house_id} not found")

    @staticmethod
    def get_latest_house_energy(db: sqlite3.Connection, house_id: int) -> Optional[Dict[str, Any]]:
        cursor = db.cursor()
        cursor.execute(
            "SELECT * FROM energy_readings WHERE house_id = ? ORDER BY timestamp DESC, id DESC LIMIT 1",
            (house_id,),
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_house_history(db: sqlite3.Connection, house_id: int, limit: int = 100) -> List[Dict[str, Any]]:
        bounded_limit = max(1, min(limit, 1000))
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT * FROM energy_readings
            WHERE house_id = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (house_id, bounded_limit),
        )
        return [dict(r) for r in cursor.fetchall()]

    @staticmethod
    def get_analytics_for_user(
        db: sqlite3.Connection,
        user: Dict[str, Any],
        period: str = "weekly",
        house_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Builds daily/weekly/monthly time-series charts and summary comparisons for permitted houses."""
        if house_id is not None:
            verify_house_access(db, user, house_id)
            target_ids = [house_id]
        else:
            target_ids = get_permitted_house_ids(db, user)

        cfg = EnergyService.get_settings_map(db)
        tariff = cfg["tariff_per_kwh"]
        now = datetime.now()
        start_dt, end_dt, period_label = EnergyService.compute_period_bounds(period, now)

        if not target_ids:
            return {
                "period": period,
                "period_label": period_label,
                "tariff_per_kwh": tariff,
                "labels": [],
                "series": [],
                "houses_summary": [],
            }

        cursor = db.cursor()
        placeholders = ",".join("?" for _ in target_ids)
        cursor.execute(
            f"SELECT id, house_name, house_number FROM houses WHERE id IN ({placeholders}) ORDER BY id ASC",
            target_ids,
        )
        houses = [dict(r) for r in cursor.fetchall()]

        # Build time buckets depending on period
        buckets: List[Tuple[datetime, datetime, str]] = []
        if period == "daily":
            # Last 24h in 4-hour intervals or hourly points for today
            cur = start_dt
            while cur <= end_dt:
                nxt = cur + timedelta(hours=2)
                buckets.append((cur, min(nxt, end_dt), cur.strftime("%H:%M")))
                cur = nxt
        elif period == "weekly":
            for i in range(6, -1, -1):
                day_start = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
                day_end = day_start.replace(hour=23, minute=59, second=59, microsecond=999999)
                buckets.append((day_start, min(day_end, now), day_start.strftime("%a %d")))
        else:
            # Monthly: bucket by day across current month (or previous month)
            cur = start_dt
            while cur <= end_dt:
                day_end = cur.replace(hour=23, minute=59, second=59, microsecond=999999)
                buckets.append((cur, min(day_end, end_dt), cur.strftime("%d %b")))
                cur = (cur + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

        labels = [b[2] for b in buckets]
        series = []
        houses_summary = []

        for h in houses:
            hid = int(h["id"])
            kwh_points: List[float] = []
            power_points: List[float] = []

            for b_start, b_end, _ in buckets:
                stats = EnergyService.compute_house_period_consumption(db, hid, b_start, b_end)
                kwh_points.append(stats["energy_kwh"])
                power_points.append(stats["avg_power_w"])

            total_stats = EnergyService.compute_house_period_consumption(db, hid, start_dt, end_dt)
            est_bill = round(total_stats["energy_kwh"] * tariff, 2)
            series.append({
                "house_id": hid,
                "house_name": h["house_name"],
                "house_number": h["house_number"],
                "energy_kwh": kwh_points,
                "avg_power_w": power_points,
            })
            houses_summary.append({
                "house_id": hid,
                "house_name": h["house_name"],
                "house_number": h["house_number"],
                "energy_kwh": total_stats["energy_kwh"],
                "avg_power_w": total_stats["avg_power_w"],
                "peak_power_w": total_stats["peak_power_w"],
                "avg_voltage_v": total_stats["avg_voltage_v"],
                "avg_pf": total_stats["avg_pf"],
                "estimated_bill": est_bill,
            })

        return {
            "period": period,
            "period_label": period_label,
            "tariff_per_kwh": tariff,
            "labels": labels,
            "series": series,
            "houses_summary": houses_summary,
        }

    @staticmethod
    def generate_sample_tick(db: sqlite3.Connection) -> Dict[str, Any]:
        """Generates one realistic sample reading per house (explicitly marked source='sample')."""
        cfg = EnergyService.get_settings_map(db)
        tariff = cfg["tariff_per_kwh"]
        now_iso = datetime.now().isoformat()
        cursor = db.cursor()
        cursor.execute("SELECT id FROM houses ORDER BY id ASC")
        house_ids = [int(r["id"]) for r in cursor.fetchall()]

        base_targets = {1: (1950.0, 420.0), 2: (940.0, 220.0), 3: (350.0, 110.0)}
        inserted = []

        for hid in house_ids:
            latest = EnergyService.get_latest_house_energy(db, hid)
            prev_energy = float(latest["energy"]) if latest else 10.0
            prev_ts = datetime.fromisoformat(latest["timestamp"]) if latest else datetime.now() - timedelta(minutes=1)
            elapsed_h = max(1 / 3600.0, min(0.5, (datetime.now() - prev_ts).total_seconds() / 3600.0))

            base_p, jitter = base_targets.get(hid, (600.0, 150.0))
            power = round(max(60.0, base_p + random.uniform(-jitter, jitter)), 1)
            voltage = round(230.0 + random.uniform(-3.0, 4.0), 1)
            pf = round(random.uniform(0.91, 0.99), 2)
            current = round(power / (voltage * pf), 2)
            frequency = round(50.0 + random.uniform(-0.08, 0.08), 2)
            energy = round(prev_energy + (power * elapsed_h) / 1000.0, 3)
            cost = round(energy * tariff, 2)

            cursor.execute(
                """
                INSERT INTO energy_readings (
                    house_id, voltage, current, power, energy, frequency, pf, cost, source, timestamp
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'sample', ?)
                """,
                (hid, voltage, current, power, energy, frequency, pf, cost, now_iso),
            )
            inserted.append({"house_id": hid, "power": power, "energy": energy, "source": "sample"})

        db.commit()
        return {"status": "success", "timestamp": now_iso, "readings": inserted}
