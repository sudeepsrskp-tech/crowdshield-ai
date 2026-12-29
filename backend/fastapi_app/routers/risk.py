"""Admin-only ML status, feature scoring, NetworkX graph risk & human-review endpoints."""

from fastapi import APIRouter, Depends, Path

from ..core.dependencies import get_risk_service, require_live_admin
from ..db.models import User
from ..ml.detector_v2 import detector_v2
from ..ml.features import AnomalyFeatureInput
from ..schemas.risk import (
    CampaignGraphRiskResponse,
    MLModelStatusResponse,
    RiskEventReviewRequest,
    RiskEventReviewResponse,
    RiskScoreResponse,
)
from ..services.risk_service import RiskService

router = APIRouter(prefix="/admin", tags=["ML & Graph Risk (v2)"])


@router.get("/ml/status", response_model=MLModelStatusResponse, summary="Get ML v2 version and holdout metrics")
def get_ml_status(_admin: User = Depends(require_live_admin)) -> MLModelStatusResponse:
    return MLModelStatusResponse(**detector_v2.get_status())


@router.post("/ml/score", response_model=RiskScoreResponse, summary="Run validated ML v2 scoring on features")
def score_transaction(
    payload: AnomalyFeatureInput,
    _admin: User = Depends(require_live_admin),
    service: RiskService = Depends(get_risk_service),
) -> RiskScoreResponse:
    return service.score_features(payload)


@router.get(
    "/campaigns/{campaign_id}/graph-risk",
    response_model=CampaignGraphRiskResponse,
    summary="Analyze NetworkX donor-campaign graph leads for a campaign",
)
def get_campaign_graph_risk(
    campaign_id: int = Path(..., ge=1),
    _admin: User = Depends(require_live_admin),
    service: RiskService = Depends(get_risk_service),
) -> CampaignGraphRiskResponse:
    return service.get_campaign_graph_risk(campaign_id)


@router.post(
    "/risk-events/{event_id}/review",
    response_model=RiskEventReviewResponse,
    summary="Record final human admin decision on a flagged risk event",
)
def review_risk_event(
    payload: RiskEventReviewRequest,
    event_id: int = Path(..., ge=1),
    admin_user: User = Depends(require_live_admin),
    service: RiskService = Depends(get_risk_service),
) -> RiskEventReviewResponse:
    return service.review_risk_event(event_id=event_id, payload=payload, admin_user=admin_user)
