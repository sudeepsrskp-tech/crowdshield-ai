"""Safe, typed FastAPI settings loaded from the project's shared environment configuration."""

from pydantic import BaseModel, ConfigDict
import os

from config import Config


class FastAPISettings(BaseModel):
    """Public-safe runtime settings exposed to FastAPI routers and services.

    Secrets (such as SECRET_KEY, JWT_SECRET_KEY, database passwords, gateway secrets, and private keys)
    are intentionally excluded from this model so they cannot be serialized into logs or responses.
    """

    model_config = ConfigDict(frozen=True)

    app_name: str = "CrowdShield AI API"
    app_version: str = "0.6.0-phase6"
    api_v2_prefix: str = "/api/v2"
    debug: bool = True
    frontend_origins: tuple[str, ...] = ("http://localhost:5173",)
    default_currency: str = "INR"
    payment_currency: str = "INR"
    usd_to_inr_rate: float = 85.0
    pow_difficulty: int = 4
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60


def _parse_origins(raw_origin: str | None) -> tuple[str, ...]:
    items = tuple(origin.strip() for origin in (raw_origin or "").split(",") if origin.strip())
    return items or ("http://localhost:5173",)


def get_settings() -> FastAPISettings:
    """Build a read-only settings snapshot from backend.config.Config."""
    return FastAPISettings(
        debug=bool(Config.DEBUG),
        frontend_origins=_parse_origins(Config.FRONTEND_ORIGIN),
        default_currency=Config.DEFAULT_CURRENCY,
        payment_currency=Config.PAYMENT_CURRENCY,
        usd_to_inr_rate=float(Config.USD_TO_INR_RATE),
        pow_difficulty=int(Config.POW_DIFFICULTY),
        jwt_algorithm=Config.JWT_ALGORITHM,
        jwt_expire_minutes=max(int(Config.JWT_EXPIRE_MINUTES), 1),
    )


def get_internal_signing_secret() -> bytes:
    """Return the server-side HMAC secret strictly for internal non-payment app tokens."""
    return str(Config.SECRET_KEY).encode("utf-8")


def get_sandbox_payment_secret() -> str:
    """Return the dedicated zero-money Sandbox payment HMAC secret (never SECRET_KEY)."""
    return str(Config.SANDBOX_PAYMENT_SECRET or "").strip()


def get_jwt_secret() -> str:
    """Return the server-side JWT signing key from environment/Config (never exposed publicly)."""
    env_jwt = (os.getenv("JWT_SECRET_KEY") or "").strip()
    if env_jwt:
        return env_jwt
    if Config.JWT_SECRET_KEY:
        return str(Config.JWT_SECRET_KEY)
    env_secret = (os.getenv("SECRET_KEY") or "").strip()
    return env_secret or str(Config.SECRET_KEY)


def get_jwt_algorithm() -> str:
    """Return the configured JWT signing algorithm (default HS256)."""
    return (os.getenv("JWT_ALGORITHM") or Config.JWT_ALGORITHM or "HS256").strip() or "HS256"
