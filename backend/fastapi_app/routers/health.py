"""Health liveness and deep readiness router exposing non-sensitive service telemetry."""

from pathlib import Path

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

from config import Config

from ..blockchain.verifier import SepoliaVerifier
from ..core.config import FastAPISettings, get_settings
from ..db.session import create_session_factory, get_db, get_database_url
from ..llm.client import BoundedLLMClient
from ..ml.detector_v2 import detector_v2
from ..schemas.common import HealthResponse, ReadinessCheckItem, ReadinessResponse
from ..workers.celery_app import resolve_broker_url

router = APIRouter(tags=["System"])


def _check_database_connectivity(request: Request) -> ReadinessCheckItem:
    override = request.app.dependency_overrides.get(get_db)
    if override is not None:
        gen = override()
        try:
            db = next(gen)
            db.execute(text("SELECT 1"))
            return ReadinessCheckItem(status="ok", detail="Database connection healthy.")
        except Exception:
            return ReadinessCheckItem(status="unavailable", detail="Database probe failed cleanly.")
        finally:
            try:
                next(gen, None)
            except Exception:
                pass

    try:
        db_url = get_database_url()
    except Exception:
        return ReadinessCheckItem(status="unconfigured", detail="DATABASE_URL is not configured.")

    try:
        session_factory = create_session_factory(db_url)
        with session_factory() as db:
            db.execute(text("SELECT 1"))
        return ReadinessCheckItem(status="ok", detail="PostgreSQL/SQLAlchemy connection healthy.")
    except Exception:
        return ReadinessCheckItem(status="unavailable", detail="Database unreachable right now.")


@router.get("/health", response_model=HealthResponse, summary="FastAPI service liveness check")
def health_check(settings: FastAPISettings = Depends(get_settings)) -> HealthResponse:
    """Return service liveness and currency configuration without exposing secrets."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        default_currency=settings.default_currency,
        payment_currency=settings.payment_currency,
        usd_to_inr_rate=settings.usd_to_inr_rate,
        docs_url="/docs",
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse, "description": "Core dependency unavailable"}},
    summary="Deep readiness probe checking database, ML model, storage, and optional integrations",
)
def readiness_check(
    request: Request,
    settings: FastAPISettings = Depends(get_settings),
):
    """Check runtime readiness safely without leaking credentials or connection URLs."""
    db_item = _check_database_connectivity(request)

    ml_info = detector_v2.get_status()
    ml_item = ReadinessCheckItem(
        status="ok" if ml_info.get("model_loaded") else "unavailable",
        detail=f"model_version={ml_info.get('model_version')} mode={ml_info.get('mode')}",
    )

    upload_root = Path(Config.PRIVATE_UPLOAD_DIR)
    try:
        upload_root.mkdir(parents=True, exist_ok=True)
        storage_item = ReadinessCheckItem(status="ok", detail="Private upload directory writable.")
    except Exception:
        storage_item = ReadinessCheckItem(status="unavailable", detail="Private upload directory inaccessible.")

    llm_ok = BoundedLLMClient().is_configured()
    llm_item = ReadinessCheckItem(
        status="ok" if llm_ok else "unconfigured",
        detail="LLM credentials configured." if llm_ok else "LLM_API_KEY not configured (503 on synthesis).",
    )

    redis_url = resolve_broker_url()
    redis_item = ReadinessCheckItem(
        status="ok" if redis_url else "unconfigured",
        detail="Celery broker configured." if redis_url else "Redis broker unconfigured (offline queued_retry mode).",
    )

    verifier = SepoliaVerifier()
    chain_item = ReadinessCheckItem(
        status="ok" if verifier.is_rpc_configured() else "unconfigured",
        detail="Sepolia RPC configured." if verifier.is_rpc_configured() else "ETHEREUM_RPC_URL not configured.",
    )

    core_ok = db_item.status == "ok" and storage_item.status == "ok"
    payload = ReadinessResponse(
        status="ready" if core_ok else "not_ready",
        service=settings.app_name,
        version=settings.app_version,
        checks={
            "database": db_item,
            "ml_detector": ml_item,
            "private_storage": storage_item,
            "llm": llm_item,
            "redis_broker": redis_item,
            "sepolia_rpc": chain_item,
        },
    )
    if not core_ok:
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=payload.model_dump())
    return payload
