import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_db
from app.core.security import get_current_user, require_admin
from app.schemas.energy import BillingGenerateRequest
from app.services.billing_service import BillingService

router = APIRouter(prefix="/api/billing", tags=["Electricity Billing"])


@router.get("", summary="Get Role-Scoped Estimated Electricity Bills & History")
def get_billing(
    period: str = Query(default="current_month", pattern=r"^(daily|weekly|current_month|previous_month)$"),
    house_id: Optional[int] = Query(default=None),
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    return BillingService.get_billing_overview(db, user, period=period, house_id=house_id)


@router.post("/generate", summary="Admin: Snapshot Estimated Bills into Database")
def generate_bills(
    payload: BillingGenerateRequest,
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return BillingService.generate_billing_records(db, payload)


@router.patch("/{bill_id}/status", summary="Admin: Update Billing Record Status")
def update_bill_status(
    bill_id: int,
    status_value: str = Query(..., pattern=r"^(estimated|generated|paid)$"),
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    try:
        return BillingService.update_bill_status(db, bill_id, status_value)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
