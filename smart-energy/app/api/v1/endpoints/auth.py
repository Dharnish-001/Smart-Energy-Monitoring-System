import sqlite3

from fastapi import APIRouter, Depends, Response

from app.api.deps import get_db
from app.core.config import settings
from app.core.security import get_current_user
from app.schemas.auth import ChangePasswordRequest, ForgotPasswordRequest, LoginRequest
from app.services.auth_service import AuthService

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=settings.SESSION_TTL_SECONDS,
    )


@router.post("/login", summary="Authenticate with username/email and password")
def login(
    payload: LoginRequest,
    response: Response,
    db: sqlite3.Connection = Depends(get_db),
):
    result = AuthService.authenticate(db, payload.identifier, payload.password)
    _set_session_cookie(response, result["token"])
    return {
        "status": "success",
        "user": result["user"],
        "permitted_house_ids": result["permitted_house_ids"],
        "access_token": result["token"],
    }


@router.post("/logout", summary="Terminate current session")
def logout(response: Response):
    response.delete_cookie(key=settings.SESSION_COOKIE_NAME, path="/")
    return {"status": "success", "message": "Logged out successfully."}


@router.get("/me", summary="Get current authenticated user and permitted houses")
def me(
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    return AuthService.get_session_context(db, user)


@router.post("/change-password", summary="Change own password")
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    new_token = AuthService.change_password(db, user["id"], payload.current_password, payload.new_password)
    _set_session_cookie(response, new_token)
    return {"status": "success", "message": "Password changed successfully."}


@router.post("/forgot-password", summary="Submit password reset request to administrator")
def forgot_password(
    payload: ForgotPasswordRequest,
    db: sqlite3.Connection = Depends(get_db),
):
    return AuthService.submit_forgot_password(db, payload.identifier)
