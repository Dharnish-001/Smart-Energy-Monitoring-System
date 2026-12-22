import sqlite3

from fastapi import APIRouter, Depends

from app.api.deps import get_db
from app.core.security import require_admin
from app.schemas.admin import (
    AdminResetPasswordRequest,
    HouseAssignmentUpdateRequest,
    HouseUpdateRequest,
    SystemSettingsUpdateRequest,
    UserCreateRequest,
    UserUpdateRequest,
)
from app.services.admin_service import AdminService
from app.services.energy_service import EnergyService

router = APIRouter(prefix="/api/admin", tags=["Administration"])


@router.get("/users", summary="Admin: List All Users and House Assignments")
def list_users(
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return {"users": AdminService.list_users(db)}


@router.post("/users", summary="Admin: Create New User Account")
def create_user(
    payload: UserCreateRequest,
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return AdminService.create_user(db, payload)


@router.put("/users/{user_id}", summary="Admin: Update User Role, Details, or Active Status")
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return AdminService.update_user(db, user_id, payload, acting_admin_id=admin["id"])


@router.post("/users/{user_id}/reset-password", summary="Admin: Reset User Password")
def reset_user_password(
    user_id: int,
    payload: AdminResetPasswordRequest,
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return AdminService.admin_reset_password(db, user_id, payload.new_password)


@router.delete("/users/{user_id}", summary="Admin: Delete User Account")
def delete_user(
    user_id: int,
    admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return AdminService.delete_user(db, user_id, acting_admin_id=admin["id"])


@router.get("/password-resets", summary="Admin: List Password Reset Requests")
def list_password_resets(
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return {"requests": AdminService.list_password_resets(db)}


@router.get("/houses", summary="Admin: List All Houses & Assigned Users")
def list_all_houses(
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return {"houses": AdminService.list_houses_with_assignments(db)}


@router.put("/houses/{house_id}", summary="Admin: Update House Details & Threshold")
def update_house(
    house_id: int,
    payload: HouseUpdateRequest,
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return AdminService.update_house(db, house_id, payload)


@router.post("/houses/{house_id}/assignments", summary="Admin: Assign Owner & Tenants to House")
def update_house_assignments(
    house_id: int,
    payload: HouseAssignmentUpdateRequest,
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return AdminService.update_house_assignments(db, house_id, payload)


@router.get("/settings", summary="Admin: Get Tariff & System Settings")
def get_settings(
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return EnergyService.get_settings_map(db)


@router.put("/settings", summary="Admin: Update Tariff, Alert Thresholds, & ESP32 API Key")
def update_settings(
    payload: SystemSettingsUpdateRequest,
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return {"status": "success", "settings": AdminService.update_settings(db, payload)}


@router.post("/simulate-tick", summary="Admin: Generate One Sample Telemetry Tick (Demo Mode)")
def simulate_tick(
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return EnergyService.generate_sample_tick(db)
