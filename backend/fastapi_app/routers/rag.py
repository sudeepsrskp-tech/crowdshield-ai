"""Admin-only Phase 11 RAG endpoints: chunk indexing, vector search, grounded Q&A & eval."""

from fastapi import APIRouter, Depends, Query

from ..core.dependencies import get_rag_service, require_live_admin
from ..db.models import User
from ..schemas.rag import (
    RagEvalReport,
    RagIndexRequest,
    RagIndexResponse,
    RagQueryRequest,
    RagQueryResponse,
    RagSearchRequest,
    RagSearchResponse,
)
from ..services.rag_service import RagService

router = APIRouter(prefix="/admin/rag", tags=["RAG Evidence Search (v2)"])


@router.post("/index", response_model=RagIndexResponse, summary="Chunk and embed completed campaign documents")
def index_campaign_rag(
    payload: RagIndexRequest,
    admin_user: User = Depends(require_live_admin),
    service: RagService = Depends(get_rag_service),
) -> RagIndexResponse:
    return service.index_campaign_documents(payload=payload, admin_user=admin_user)


@router.post("/search", response_model=RagSearchResponse, summary="Campaign-isolated pgvector / cosine chunk retrieval")
def search_campaign_rag(
    payload: RagSearchRequest,
    _admin: User = Depends(require_live_admin),
    service: RagService = Depends(get_rag_service),
) -> RagSearchResponse:
    return service.search_campaign_evidence(payload)


@router.post("/query", response_model=RagQueryResponse, summary="Grounded citation-verified RAG answer over retrieved chunks")
def query_campaign_rag(
    payload: RagQueryRequest,
    admin_user: User = Depends(require_live_admin),
    service: RagService = Depends(get_rag_service),
) -> RagQueryResponse:
    return service.answer_campaign_question(payload=payload, admin_user=admin_user)


@router.get("/eval", response_model=RagEvalReport, summary="Run offline Hit@K and MRR retrieval benchmark over synthetic evidence")
def evaluate_rag(
    top_k: int = Query(default=2, ge=1, le=5),
    _admin: User = Depends(require_live_admin),
    service: RagService = Depends(get_rag_service),
) -> RagEvalReport:
    return service.run_synthetic_eval(top_k=top_k)
