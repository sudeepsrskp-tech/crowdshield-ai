"""Admin-only LangGraph investigation runner & human-in-the-loop review endpoints."""

from fastapi import APIRouter, Depends, Path, Query

from ..core.dependencies import get_investigation_service, require_live_admin
from ..db.models import User
from ..schemas.investigation import (
    InvestigationClearResponse,
    InvestigationDecisionRequest,
    InvestigationListResponse,
    InvestigationRead,
    InvestigationRunRequest,
)
from ..services.investigation_service import InvestigationService

router = APIRouter(prefix="/admin/investigations", tags=["LangGraph Investigation Agent (v2)"])


@router.post("/run", response_model=InvestigationRead, summary="Run read-only LangGraph investigation workflow")
def run_investigation(
    payload: InvestigationRunRequest,
    admin_user: User = Depends(require_live_admin),
    service: InvestigationService = Depends(get_investigation_service),
) -> InvestigationRead:
    return service.run_investigation(payload=payload, admin_user=admin_user)


@router.get("", response_model=InvestigationListResponse, summary="List investigation cases")
def list_investigations(
    campaign_id: int | None = Query(default=None, ge=1),
    _admin: User = Depends(require_live_admin),
    service: InvestigationService = Depends(get_investigation_service),
) -> InvestigationListResponse:
    return service.list_investigations(campaign_id=campaign_id)


@router.get("/{investigation_id}", response_model=InvestigationRead, summary="Inspect a single investigation draft")
def get_investigation(
    investigation_id: int = Path(..., ge=1),
    _admin: User = Depends(require_live_admin),
    service: InvestigationService = Depends(get_investigation_service),
) -> InvestigationRead:
    return service.get_investigation(investigation_id)


@router.delete(
    "/{investigation_id}",
    response_model=InvestigationClearResponse,
    summary="Permanently clear a completed or failed investigation case (admin only)",
)
def clear_investigation(
    investigation_id: int = Path(..., ge=1),
    admin: User = Depends(require_live_admin),
    service: InvestigationService = Depends(get_investigation_service),
):
    return service.clear_investigation(investigation_id=investigation_id, admin=admin)


@router.post(
    "/{investigation_id}/decision",
    response_model=InvestigationRead,
    summary="Record explicit human administrator decision on an investigation draft",
)
def decide_investigation(
    payload: InvestigationDecisionRequest,
    investigation_id: int = Path(..., ge=1),
    admin_user: User = Depends(require_live_admin),
    service: InvestigationService = Depends(get_investigation_service),
) -> InvestigationRead:
    return service.decide_investigation(
        investigation_id=investigation_id,
        payload=payload,
        admin_user=admin_user,
    )
