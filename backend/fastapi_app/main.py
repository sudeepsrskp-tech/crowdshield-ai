"""FastAPI application entrypoint running side-by-side with the legacy Flask API."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import logging

from .core.config import FastAPISettings, get_jwt_secret, get_settings
from .core.errors import register_exception_handlers
from .core.logging_config import configure_logging, request_logging_middleware
from .routers import auth, blockchain, campaigns, documents, donations, health, investigations, llm, payments, rag, risk

_logger = logging.getLogger("crowdshield.fastapi")
_INSECURE_SECRET_MARKERS = ("DEV-ONLY-INSECURE", "CHANGE-THIS", "REPLACE-WITH", "YOUR_")


def create_fastapi_app(settings: FastAPISettings | None = None) -> FastAPI:
    """Build and configure the CrowdShield AI FastAPI application instance."""
    cfg = settings or get_settings()
    configure_logging()

    if not cfg.debug and any(m in get_jwt_secret().upper() for m in _INSECURE_SECRET_MARKERS):
        _logger.warning("JWT signing secret appears to use a placeholder in non-debug mode; configure JWT_SECRET_KEY.")

    fastapi_app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description="Parallel FastAPI v2 backend for CrowdShield AI (coexists with Flask v1 on :5000).",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    fastapi_app.middleware("http")(request_logging_middleware)
    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.frontend_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    register_exception_handlers(fastapi_app)

    fastapi_app.include_router(health.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(auth.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(campaigns.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(campaigns.admin_router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(donations.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(payments.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(payments.admin_router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(risk.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(documents.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(llm.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(rag.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(investigations.router, prefix=cfg.api_v2_prefix)
    fastapi_app.include_router(blockchain.router, prefix=cfg.api_v2_prefix)

    return fastapi_app


app = create_fastapi_app()
