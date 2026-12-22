import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_db
from app.core.security import (
    get_current_user,
    verify_esp32_or_admin,
    verify_house_access,
)
from app.schemas.energy import EnergyData, TelemetrySyncPayload, TotalData
from app.services.energy_service import EnergyService

router = APIRouter(prefix="/api", tags=["Energy Telemetry & Monitoring"])


@router.get("/dashboard", summary="Get Role-Scoped Dashboard Telemetry")
def dashboard(
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    return EnergyService.get_dashboard_summary(db, user)


@router.get("/houses", summary="List Permitted Houses with Latest Readings")
def list_permitted_houses(
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    summary = EnergyService.get_dashboard_summary(db, user)
    return {
        "houses": summary["houses"],
        "tariff_per_kwh": summary["tariff_per_kwh"],
        "data_source": summary["data_source"],
        "data_source_label": summary["data_source_label"],
    }


@router.get("/houses/{house_id}", summary="Get Single Permitted House Details")
def get_house_detail(
    house_id: int,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    verify_house_access(db, user, house_id)
    try:
        return EnergyService.get_house_detail(db, user, house_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/houses/{house_id}/readings", summary="Get House Reading History (RBAC Protected)")
@router.get("/history/{house_id}", summary="Get House Reading History (RBAC Protected)")
def house_history(
    house_id: int,
    limit: int = Query(default=100, ge=1, le=1000),
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    verify_house_access(db, user, house_id)
    rows = EnergyService.get_house_history(db, house_id, limit)
    return {"house_id": house_id, "count": len(rows), "data": rows}


@router.get("/energy/{house_id}/latest", summary="Get Latest House Telemetry (RBAC Protected)")
def latest_house_data(
    house_id: int,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    verify_house_access(db, user, house_id)
    data = EnergyService.get_latest_house_energy(db, house_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"No telemetry recorded for House {house_id}.")
    return data


@router.get("/analytics", summary="Get Daily / Weekly / Monthly Consumption Analytics (RBAC Protected)")
def analytics(
    period: str = Query(default="weekly", pattern=r"^(daily|weekly|current_month|previous_month)$"),
    house_id: Optional[int] = Query(default=None),
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    return EnergyService.get_analytics_for_user(db, user, period=period, house_id=house_id)


@router.post("/energy/{house_id}", summary="ESP32 / Admin Telemetry Ingestion for Single House")
def receive_energy(
    house_id: int,
    data: EnergyData,
    source: str = Depends(verify_esp32_or_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    try:
        record_id, timestamp, computed_cost = EnergyService.record_house_energy(db, house_id, data, source=source)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {
        "status": "success",
        "message": f"House {house_id} telemetry recorded",
        "record_id": record_id,
        "house_id": house_id,
        "source": source,
        "data": {
            "voltage": data.voltage,
            "current": data.current,
            "power": data.power,
            "energy": data.energy,
            "frequency": data.frequency,
            "pf": data.pf,
            "cost": computed_cost,
        },
        "timestamp": timestamp,
    }


@router.post("/telemetry/sync", summary="ESP32 / Admin Batch Telemetry Synchronization")
def sync_telemetry(
    payload: TelemetrySyncPayload,
    source: str = Depends(verify_esp32_or_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    saved_records, timestamp = EnergyService.sync_telemetry_batch(db, payload, source=source)
    return {
        "status": "success",
        "source": source,
        "message": f"Persisted telemetry for houses {saved_records}",
        "timestamp": timestamp,
        "houses_synced": len(saved_records),
    }


@router.post("/total", summary="ESP32 / Admin Aggregate Telemetry Ingestion")
def receive_total(
    data: TotalData,
    _source: str = Depends(verify_esp32_or_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    record_id, timestamp, computed_cost = EnergyService.record_total_energy(db, data)
    return {
        "status": "success",
        "record_id": record_id,
        "data": {"power": data.power, "energy": data.energy, "cost": computed_cost},
        "timestamp": timestamp,
    }
