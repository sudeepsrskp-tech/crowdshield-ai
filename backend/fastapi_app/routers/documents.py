"""Private document upload, OCR processing trigger, and admin review endpoints."""

from fastapi import APIRouter, Depends, File, Path, UploadFile, status
from fastapi.responses import Response

from config import Config

from ..core.dependencies import (
    get_document_service,
    get_ocr_dispatcher,
    require_live_admin,
    require_live_user,
)
from ..db.models import User
from ..documents.validator import sanitize_filename
from ..schemas.document import (
    DocumentFindingRead,
    DocumentFindingReviewRequest,
    DocumentFindingReviewResponse,
    DocumentListResponse,
    DocumentUploadResponse,
)
from ..services.document_service import DocumentService
from ..workers.celery_app import OcrTaskDispatcher

router = APIRouter(tags=["Documents & OCR (v2)"])


@router.post(
    "/campaigns/{campaign_id}/documents",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload supporting PDF/PNG/JPEG privately for async OCR processing",
)
async def upload_campaign_document(
    campaign_id: int = Path(..., ge=1),
    file: UploadFile = File(...),
    user: User = Depends(require_live_user),
    service: DocumentService = Depends(get_document_service),
    dispatcher: OcrTaskDispatcher = Depends(get_ocr_dispatcher),
) -> DocumentUploadResponse:
    raw_bytes = await file.read(int(Config.MAX_UPLOAD_BYTES) + 1)
    return service.upload_document(
        campaign_id=campaign_id,
        user=user,
        filename=file.filename,
        content_type=file.content_type,
        raw_bytes=raw_bytes,
        dispatcher=dispatcher,
    )


@router.get(
    "/campaigns/{campaign_id}/documents",
    response_model=DocumentListResponse,
    summary="List uploaded documents and OCR status (owner or admin only)",
)
def list_campaign_documents(
    campaign_id: int = Path(..., ge=1),
    user: User = Depends(require_live_user),
    service: DocumentService = Depends(get_document_service),
) -> DocumentListResponse:
    return service.list_campaign_documents(campaign_id, user)


@router.get(
    "/documents/{document_id}/download",
    summary="Download private document file cleanly (owner or admin only)",
)
def download_document(
    document_id: int = Path(..., ge=1),
    user: User = Depends(require_live_user),
    service: DocumentService = Depends(get_document_service),
) -> Response:
    filename, mime_type, data = service.download_document(document_id, user)
    safe_dl_name = sanitize_filename(filename)
    return Response(
        content=data,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_dl_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/admin/documents/{document_id}/process",
    response_model=DocumentFindingRead,
    summary="Admin-only run or retry OCR/PDF extraction on an uploaded document",
)
def process_document_now(
    document_id: int = Path(..., ge=1),
    admin_user: User = Depends(require_live_admin),
    service: DocumentService = Depends(get_document_service),
) -> DocumentFindingRead:
    return service.process_document(document_id=document_id, actor_id=admin_user.id)


@router.post(
    "/admin/document-findings/{finding_id}/review",
    response_model=DocumentFindingReviewResponse,
    summary="Admin-only confirm or mark uncertain on an OCR extraction finding",
)
def review_document_finding(
    payload: DocumentFindingReviewRequest,
    finding_id: int = Path(..., ge=1),
    admin_user: User = Depends(require_live_admin),
    service: DocumentService = Depends(get_document_service),
) -> DocumentFindingReviewResponse:
    return service.review_finding(finding_id=finding_id, payload=payload, admin_user=admin_user)
