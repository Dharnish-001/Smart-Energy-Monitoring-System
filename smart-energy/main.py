"""
Top-level entry point for the Smart Energy Monitoring and Billing System.

Run with:
    uvicorn main:app --reload
    python main.py
"""

import uvicorn
from app.main import app
from app.api.deps import get_db
from app.schemas import (
    AdminResetPasswordRequest,
    BillingGenerateRequest,
    ChangePasswordRequest,
    EnergyData,
    ForgotPasswordRequest,
    HouseAssignmentUpdateRequest,
    HouseUpdateRequest,
    LoginRequest,
    SystemSettingsUpdateRequest,
    TelemetrySyncHouseItem,
    TelemetrySyncPayload,
    TotalData,
    UserCreateRequest,
    UserUpdateRequest,
)

__all__ = [
    "app",
    "get_db",
    "EnergyData",
    "TotalData",
    "TelemetrySyncHouseItem",
    "TelemetrySyncPayload",
    "BillingGenerateRequest",
    "LoginRequest",
    "ChangePasswordRequest",
    "ForgotPasswordRequest",
    "UserCreateRequest",
    "UserUpdateRequest",
    "AdminResetPasswordRequest",
    "HouseUpdateRequest",
    "HouseAssignmentUpdateRequest",
    "SystemSettingsUpdateRequest",
]

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
