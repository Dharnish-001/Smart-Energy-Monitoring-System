import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_db
from app.core.security import get_current_user, require_admin, verify_house_access
from app.schemas.report import EmailReportPayload, SeparateEmailsPayload
from app.schemas.scheduler import SchedulerConfigModel
from app.services.report_service import ReportService

router = APIRouter(prefix="/api/reports", tags=["Reports & Scheduling"])


@router.post("/send-email", summary="Dispatch Single Energy Statement Email (RBAC Protected)")
def send_report_email(
    payload: EmailReportPayload,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    if payload.house_id is not None:
        verify_house_access(db, user, payload.house_id)
    elif user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can dispatch combined system reports.",
        )
    return ReportService.send_report_email(db, payload)


@router.post("/send-separate-emails", summary="Admin: Dispatch Separate House Statement Emails")
def send_separate_emails(
    batch: SeparateEmailsPayload,
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return ReportService.send_separate_emails(db, batch)


@router.get("/email-logs", summary="Admin: Get Report Email Dispatch Logs")
def email_logs(
    limit: int = Query(default=50, ge=1, le=500),
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = ReportService.get_email_logs(db, limit)
    return {"count": len(rows), "data": rows}


@router.delete("/email-logs", summary="Admin: Clear Report Email Audit Logs")
def clear_email_logs(
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    ReportService.clear_email_logs(db)
    return {"status": "success", "message": "Email audit history cleared"}


@router.get("/schedule", summary="Admin: Get Automated Scheduler Configuration")
def get_schedule(
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    return ReportService.get_scheduler_config(db)


@router.post("/schedule", summary="Admin: Update Automated Scheduler Configuration")
def update_schedule(
    config: SchedulerConfigModel,
    _admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    config_data, now_iso = ReportService.update_scheduler_config(db, config)
    return {
        "status": "success",
        "message": "Scheduler configuration persisted in database",
        "config": config_data,
        "updated_at": now_iso,
    }
