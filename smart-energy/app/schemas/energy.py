from typing import List, Optional
from pydantic import BaseModel, Field


class EnergyData(BaseModel):
    """Telemetry payload received from an individual PZEM-004T energy meter via ESP32."""
    voltage: float = Field(..., ge=0, description="AC Voltage (V)")
    current: float = Field(..., ge=0, description="AC Current (A)")
    power: float = Field(..., ge=0, description="Active Power (W)")
    energy: float = Field(..., ge=0, description="Accumulated Energy (kWh)")
    frequency: float = Field(default=50.0, ge=0, description="Grid Frequency (Hz)")
    pf: float = Field(default=1.0, ge=0, le=1.0, description="Power Factor (0.00 - 1.00)")
    cost: Optional[float] = Field(default=None, ge=0, description="Computed Energy Cost (₹); auto-calculated if omitted")


class TotalData(BaseModel):
    """Aggregate total consumption across all monitored houses."""
    power: float = Field(..., ge=0, description="Aggregate Real-Time Active Power (W)")
    energy: float = Field(..., ge=0, description="Aggregate Energy (kWh)")
    cost: Optional[float] = Field(default=None, ge=0, description="Aggregate Cost (₹); auto-calculated if omitted")


class TelemetrySyncHouseItem(BaseModel):
    """Individual house telemetry item in batch sync."""
    house_id: int
    voltage: float = Field(..., ge=0)
    current: float = Field(..., ge=0)
    power: float = Field(..., ge=0)
    energy: float = Field(..., ge=0)
    frequency: float = 50.0
    pf: float = Field(default=1.0, ge=0, le=1.0)
    cost: Optional[float] = Field(default=None, ge=0)


class TelemetrySyncPayload(BaseModel):
    """Batch payload synchronizing telemetry for multiple houses."""
    houses: List[TelemetrySyncHouseItem]
    total: Optional[TotalData] = None


class BillingGenerateRequest(BaseModel):
    """Admin request to generate persisted billing records for a period."""
    billing_period: str = Field(..., min_length=2, max_length=60)
    period_scope: str = Field(default="current_month", pattern=r"^(daily|weekly|current_month|previous_month)$")
    status: str = Field(default="generated", pattern=r"^(estimated|generated|paid)$")
