"""Password hashing (scrypt via Werkzeug) and JWT signing/verification (PyJWT)."""

import time
from typing import Any

import jwt
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config

from .config import get_jwt_algorithm, get_jwt_secret
from .errors import UnauthorizedError


def hash_password(password: str) -> str:
    """Hash a plain-text password with salted scrypt (compatible with existing MySQL hashes)."""
    return generate_password_hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Safely verify a plain-text password against a stored password hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return bool(check_password_hash(password_hash, plain_password))
    except ValueError:
        return False


def create_access_token(
    user_id: int,
    username: str,
    is_admin: bool = False,
    profile_complete: bool = False,
    token_version: int = 1,
    ttl_seconds: int | None = None,
) -> tuple[str, int]:
    """Sign a stateless HS256 JWT carrying subject ID, role flags, and revocation version."""
    lifetime = int(ttl_seconds) if ttl_seconds is not None else max(int(Config.JWT_EXPIRE_MINUTES), 1) * 60
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": str(int(user_id)),
        "username": username,
        "is_admin": bool(is_admin),
        "profile_complete": bool(profile_complete),
        "ver": int(token_version),
        "type": "access",
        "iat": now,
        "exp": now + lifetime,
    }
    token = jwt.encode(payload, get_jwt_secret(), algorithm=get_jwt_algorithm())
    return token, max(lifetime, 0)


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify JWT signature, algorithm, expiration, and required claims cleanly."""
    if not token or not isinstance(token, str):
        raise UnauthorizedError("Invalid authentication token")

    try:
        claims = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[get_jwt_algorithm()],
            options={"require": ["exp", "sub"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Authentication token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid authentication token") from exc

    if claims.get("type") != "access":
        raise UnauthorizedError("Invalid token type")

    try:
        user_id = int(claims["sub"])
        username = str(claims["username"])
        token_version = int(claims.get("ver", 1))
    except (KeyError, TypeError, ValueError) as exc:
        raise UnauthorizedError("Malformed authentication claims") from exc

    return {
        "user_id": user_id,
        "username": username,
        "is_admin": bool(claims.get("is_admin", False)),
        "profile_complete": bool(claims.get("profile_complete", False)),
        "token_version": token_version,
    }
