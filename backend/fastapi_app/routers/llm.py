"""Admin-only bounded LLM status, evidence briefing & embedding preview endpoints."""

from fastapi import APIRouter, Depends

from ..core.dependencies import get_llm_service, require_live_admin
from ..db.models import User
from ..llm.client import BoundedLLMClient
from ..schemas.llm import (
    CampaignBriefingRequest,
    CampaignBriefingResponse,
    EmbeddingPreviewRequest,
    EmbeddingPreviewResponse,
    LLMStatusResponse,
)
from ..services.llm_service import LLMService

router = APIRouter(prefix="/admin/llm", tags=["Generative AI / LLM (v2)"])


@router.get("/status", response_model=LLMStatusResponse, summary="Get bounded LLM configuration status")
def get_llm_status(_admin: User = Depends(require_live_admin)) -> LLMStatusResponse:
    """Return provider/model/budget settings safely without exposing LLM_API_KEY or needing DB."""
    return BoundedLLMClient().get_status()


@router.post(
    "/briefing",
    response_model=CampaignBriefingResponse,
    summary="Generate structured, injection-guarded evidence briefing for a campaign",
)
def generate_briefing(
    payload: CampaignBriefingRequest,
    admin_user: User = Depends(require_live_admin),
    service: LLMService = Depends(get_llm_service),
) -> CampaignBriefingResponse:
    return service.generate_campaign_briefing(payload=payload, admin_user=admin_user)


@router.post(
    "/embed-preview",
    response_model=EmbeddingPreviewResponse,
    summary="Verify embedding API dimensions for Phase 11 RAG pipeline",
)
def embed_preview(
    payload: EmbeddingPreviewRequest,
    _admin: User = Depends(require_live_admin),
    service: LLMService = Depends(get_llm_service),
) -> EmbeddingPreviewResponse:
    return service.preview_embedding(payload)
