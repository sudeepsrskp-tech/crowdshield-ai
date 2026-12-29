"""FastAPI v2 authentication and RBAC endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Path, Request, status
from fastapi.responses import JSONResponse

from utils.rate_limit import SlidingWindowLimiter
from ..core.dependencies import get_auth_service, require_live_admin, require_live_user
from ..core.errors import BusinessValidationError
from ..db.models import User
from ..schemas.auth import (
    AdminUnblockResponse,
    AuthConfigResponse,
    LoginRequest,
    LoginSuccessResponse,
    LoginUncertainResponse,
    MeResponse,
    PasswordChangeRequest,
    PasswordChangeResponse,
    ProfileUpdateRequest,
    ProfileUpdateResponse,
    RegisterRequest,
    RegisterResponse,
    UserPublic,
)
from ..services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication (v2)"])
_V2_LOGIN_LIMITER = SlidingWindowLimiter(max_requests=25, window_seconds=60)
_V2_REGISTER_LIMITER = SlidingWindowLimiter(max_requests=15, window_seconds=60)
_V2_PW_CHANGE_LIMITER = SlidingWindowLimiter(max_requests=5, window_seconds=300)


def _v2_rate_key(request: Request, suffix: str = "") -> str:
    from config import Config

    ip = ""
    if Config.TRUST_PROXY_HEADERS:
        ip = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    if not ip:
        ip = request.client.host if request.client else "local"
    return f"{id(request.app)}:{ip}:{suffix}"


def _enforce_rate_limit(limiter: SlidingWindowLimiter, key: str, label: str) -> None:
    allowed, retry_after = limiter.allow(key)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many {label} attempts. Please wait {retry_after}s and try again.",
        )


@router.get("/config", response_model=AuthConfigResponse, summary="Get public auth & PoW settings")
def get_auth_config() -> AuthConfigResponse:
    """Expose non-sensitive PoW difficulty, thresholds, lockout window, and JWT lifetime."""
    return AuthService.get_public_config()


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account with PoW and optional keystroke enrollment",
)
def register(
    payload: RegisterRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
) -> RegisterResponse:
    _enforce_rate_limit(_V2_REGISTER_LIMITER, _v2_rate_key(request, "reg"), "registration")
    return service.register(payload)


@router.post(
    "/login",
    response_model=LoginSuccessResponse | LoginUncertainResponse,
    responses={
        202: {"model": LoginUncertainResponse, "description": "Biometric check uncertain; retry or fallback"},
        401: {"description": "Invalid credentials or failed attempt countdown"},
        403: {"description": "Account blocked for 6 hours due to failed passwords or suspicious typing"},
        429: {"description": "Too many sign-in requests from this client"},
    },
    summary="Authenticate with password, Proof-of-Work, and keystroke dynamics",
)
def login(
    payload: LoginRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
):
    _enforce_rate_limit(_V2_LOGIN_LIMITER, _v2_rate_key(request, "login"), "sign-in")
    result = service.login(payload)
    if isinstance(result, LoginUncertainResponse):
        return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=result.model_dump())
    return result


@router.get("/me", response_model=MeResponse, summary="Get current authenticated user profile")
def get_me(user: User = Depends(require_live_user)) -> MeResponse:
    return MeResponse(user=UserPublic.model_validate(user))


@router.put("/profile", response_model=ProfileUpdateResponse, summary="Update profile fields")
def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(require_live_user),
    service: AuthService = Depends(get_auth_service),
) -> ProfileUpdateResponse:
    return service.update_profile(user, payload)


@router.put("/password", response_model=PasswordChangeResponse, summary="Change password and rotate JWT")
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    user: User = Depends(require_live_user),
    service: AuthService = Depends(get_auth_service),
) -> PasswordChangeResponse:
    try:
        return service.change_password(user, payload)
    except BusinessValidationError as exc:
        if "Current password is incorrect" in exc.message:
            _enforce_rate_limit(
                _V2_PW_CHANGE_LIMITER,
                _v2_rate_key(request, f"pw:{user.id}"),
                "incorrect password",
            )
        raise


@router.post(
    "/admin/users/{user_id}/unblock",
    response_model=AdminUnblockResponse,
    summary="Admin-only endpoint to unblock a locked user account",
)
def admin_unblock_user(
    user_id: int = Path(..., ge=1, description="Target user ID to unblock"),
    admin_user: User = Depends(require_live_admin),
    service: AuthService = Depends(get_auth_service),
) -> AdminUnblockResponse:
    return service.admin_unblock_user(user_id, admin_user)
