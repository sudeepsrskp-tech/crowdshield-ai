"""Pydantic validation and response schemas for FastAPI v2 authentication & RBAC."""

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthConfigResponse(BaseModel):
    """Public authentication & biometric threshold settings (no secrets exposed)."""

    pow_difficulty: int
    uncertainty_threshold: float
    suspicion_threshold: float
    max_failed_login_attempts: int
    login_block_hours: int
    jwt_expire_minutes: int


class RegisterRequest(BaseModel):
    """Validated user registration payload including PoW nonce and optional keystroke sample."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=50)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    pow_nonce: int = Field(default=0, ge=0)
    keystroke: dict[str, Any] | None = None

    @field_validator("username", mode="before")
    @classmethod
    def strip_username(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, value: str) -> str:
        if not _EMAIL_RE.match(value):
            raise ValueError("Invalid email address format.")
        return value


class LoginRequest(BaseModel):
    """Validated login payload supporting password + keystroke biometrics + PoW + fallback."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)
    pow_nonce: int = Field(default=0, ge=0)
    keystroke: dict[str, Any] | None = None
    use_fallback: bool = False
    fallback_token: str | None = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class UserPublic(BaseModel):
    """Safe user profile DTO — intentionally excludes password_hash and security internals."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    is_admin: bool
    profile_complete: bool
    full_name: str | None = None
    phone: str | None = None
    street_address: str | None = None
    city: str | None = None
    country: str | None = None
    bio: str | None = None


class RegisterResponse(BaseModel):
    """Response returned on successful user registration."""

    message: str
    biometric_enrolled: bool
    user: UserPublic


class LoginSuccessResponse(BaseModel):
    """JWT + user profile returned after password and biometric verification succeed."""

    authenticated: Literal[True] = True
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    message: str
    biometric_status: str
    user: UserPublic
    fallback_reason: str | None = None
    long_press_detected: bool | None = None
    typo_detected: bool | None = None


class LoginUncertainResponse(BaseModel):
    """HTTP 202 challenge returned when keystrokes match neither cleanly nor suspiciously."""

    authenticated: Literal[False] = False
    biometric_status: Literal["uncertain"] = "uncertain"
    message: str
    reasons: list[str]
    long_press_detected: bool
    typo_detected: bool
    can_retry: bool = True
    can_fallback: bool = True
    fallback_token: str


class MeResponse(BaseModel):
    user: UserPublic


class ProfileUpdateRequest(BaseModel):
    """Validated user profile update payload calculating profile_complete cleanly."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(default="", max_length=100)
    phone: str = Field(default="", max_length=20)
    street_address: str = Field(default="", max_length=255)
    city: str = Field(default="", max_length=100)
    country: str = Field(default="", max_length=100)
    bio: str = Field(default="", max_length=500)

    @field_validator("full_name", "phone", "street_address", "city", "country", "bio", mode="before")
    @classmethod
    def clean_optional_strings(cls, value: object) -> str:
        if value is None:
            return ""
        return value.strip() if isinstance(value, str) else str(value)


class ProfileUpdateResponse(BaseModel):
    message: str
    profile_complete: bool
    user: UserPublic


class PasswordChangeRequest(BaseModel):
    """Password update payload that also rotates JWT token_version cleanly."""

    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)
    keystroke: dict[str, Any] | None = None


class PasswordChangeResponse(BaseModel):
    message: str
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class AdminUnblockResponse(BaseModel):
    message: str
    user_id: int
    unblocked_count: int
