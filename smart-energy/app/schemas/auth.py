from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """Authentication request accepting username or email and password (role is never client-selected)."""
    identifier: str = Field(..., min_length=1, description="Username or email address")
    password: str = Field(..., min_length=1, description="Account password")


class ChangePasswordRequest(BaseModel):
    """Authenticated user password update request."""
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)


class ForgotPasswordRequest(BaseModel):
    """Password reset request submitted from the login page."""
    identifier: str = Field(..., min_length=1, description="Registered username or email address")
