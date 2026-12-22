from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class UserCreateRequest(BaseModel):
    """Admin payload to create a new user account."""
    username: str = Field(..., min_length=2, max_length=40, pattern=r"^[a-zA-Z0-9_.-]+$")
    name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    role: Literal["admin", "owner", "tenant"]
    house_ids: List[int] = Field(default_factory=list)


class UserUpdateRequest(BaseModel):
    """Admin payload to update an existing user's details, role, or active flag."""
    name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    email: Optional[str] = Field(default=None, min_length=3, max_length=120)
    role: Optional[Literal["admin", "owner", "tenant"]] = None
    is_active: Optional[bool] = None


class AdminResetPasswordRequest(BaseModel):
    """Admin payload to reset a user's password."""
    new_password: str = Field(..., min_length=6, max_length=128)


class HouseUpdateRequest(BaseModel):
    """Admin payload to edit house metadata and alert thresholds."""
    house_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    house_number: Optional[str] = Field(default=None, min_length=1, max_length=30)
    description: Optional[str] = Field(default=None, max_length=200)
    device_id: Optional[str] = Field(default=None, max_length=60)
    high_power_threshold_w: Optional[float] = Field(default=None, gt=50, le=50000)


class HouseAssignmentUpdateRequest(BaseModel):
    """Admin payload to assign owner and tenants to a specific house."""
    owner_id: Optional[int] = Field(default=None, description="Assigned owner user ID or null for none")
    tenant_ids: List[int] = Field(default_factory=list, description="Assigned tenant user IDs")


class SystemSettingsUpdateRequest(BaseModel):
    """Admin payload to configure tariff, alert thresholds, and ESP32 API key."""
    tariff_per_kwh: Optional[float] = Field(default=None, gt=0.1, le=100.0)
    high_power_threshold_w: Optional[float] = Field(default=None, gt=50.0, le=50000.0)
    alert_voltage_min: Optional[float] = Field(default=None, ge=100.0, le=240.0)
    alert_voltage_max: Optional[float] = Field(default=None, ge=210.0, le=300.0)
    alert_pf_min: Optional[float] = Field(default=None, ge=0.1, le=1.0)
    esp32_api_key: Optional[str] = Field(default=None, min_length=8, max_length=128)
