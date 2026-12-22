# ⚡ VoltGuard IoT — Smart Multi-House Energy Monitoring & Billing System

A full-stack **FastAPI + SQLite + Responsive Web Dashboard** for monitoring electricity consumption across three houses using **ESP32-WROOM-32** and **PZEM-004T** energy meters, featuring strict **Role-Based Access Control (RBAC)** across **Admin**, **House Owner**, and **Rental Person (Tenant)** roles.

---

## 🔐 Demonstration Accounts

> **Important:** These accounts are provided strictly for testing and academic demonstration. Change all default passwords before deploying to a live network.

| Role | Username | Email | Password | Permitted Houses |
|---|---|---|---|---|
| **Admin** | `admin` | `admin@voltguard.local` | `Admin123` | House 1, House 2, House 3 (Full System) |
| **House Owner** | `owner` | `owner@voltguard.local` | `Owner123` | House 1 & House 2 only |
| **Rental Person 1** | `tenant1` | `tenant1@voltguard.local` | `Tenant123` | House 1 only |
| **Rental Person 2** | `tenant2` | `tenant2@voltguard.local` | `Tenant123` | House 2 only |
| **Rental Person 3** | `tenant3` | `tenant3@voltguard.local` | `Tenant123` | House 3 only |

---

## 🚀 Quickstart

```bash
cd smart-energy
pip install -r requirements.txt
uvicorn main:app --reload
```

- **Web Dashboard / Login**: [http://localhost:8000](http://localhost:8000)
- **Interactive API Docs (Swagger)**: [http://localhost:8000/docs](http://localhost:8000/docs)

*(If port `8000` is occupied by another local service, pass `--port 8001`.)*

---

## 🗄️ Database Entities (`energy.db`)

- `users`: `id`, `username`, `name`, `email`, `password_hash` (PBKDF2-HMAC-SHA256), `role` (`admin` / `owner` / `tenant`), `is_active`, `is_demo`, `must_change_password`, `token_version`
- `houses`: `id`, `house_name`, `house_number`, `description`, `assigned_owner_id`, `device_id`, `high_power_threshold_w`
- `house_assignments`: `user_id`, `house_id`, `access_permission`
- `energy_readings`: `id`, `house_id`, `voltage`, `current`, `power`, `energy`, `frequency`, `pf`, `cost`, `source` (`sample` / `esp32`), `timestamp`
- `billing`: `id`, `house_id`, `energy_consumed`, `tariff`, `total_amount`, `billing_period`, `is_estimated`, `status`
- `system_settings` & `password_reset_requests`

---

## 📡 ESP32 + PZEM-004T Integration

Sample telemetry is pre-seeded and clearly labeled `source = "sample"` so demonstration data is never presented as physical meter hardware. When ready to connect physical ESP32 hardware over Wi-Fi, send readings with the configured `X-API-Key` header (default `voltguard-esp32-key`, configurable in **Admin → Settings**):

```http
POST /api/energy/1
Content-Type: application/json
X-API-Key: voltguard-esp32-key

{
  "voltage": 231.4,
  "current": 4.25,
  "power": 942.5,
  "energy": 189.420,
  "frequency": 50.0,
  "pf": 0.96
}
```

---

## 🧪 Automated RBAC & API Tests

```bash
cd smart-energy
python -m unittest tests/test_rbac_and_api.py -v
```
