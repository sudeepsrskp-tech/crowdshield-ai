"""Document upload, private retrieval, async OCR dispatch, and admin finding review."""

from datetime import datetime, timezone
from decimal import Decimal
import logging
from pathlib import Path
from typing import Any, Callable

from PIL import Image

import currency as cur_helper

from ..core.errors import ForbiddenError, NotFoundError
from ..db.models import User
from ..documents.extractor import extract_document_content, parse_structured_fields
from ..documents.storage import PrivateStorage
from ..documents.validator import validate_upload_bytes
from ..repositories.document_repo import DocumentRepository
from ..schemas.document import (
    DocumentFindingRead,
    DocumentFindingReviewRequest,
    DocumentFindingReviewResponse,
    DocumentListResponse,
    DocumentSummary,
    DocumentUploadResponse,
)

logger = logging.getLogger("crowdshield.documents")


class DocumentService:
    """Handles campaign proof uploads privately with strict authorization and OCR extraction."""

    def __init__(
        self,
        repo: DocumentRepository,
        storage: PrivateStorage | None = None,
        ocr_fn: Callable[[Image.Image], tuple[str, float]] | None = None,
    ):
        self.repo = repo
        self.storage = storage or PrivateStorage()
        self.ocr_fn = ocr_fn

    def upload_document(
        self,
        *,
        campaign_id: int,
        user: User,
        filename: str | None,
        content_type: str | None,
        raw_bytes: bytes,
        dispatcher: Any,
    ) -> DocumentUploadResponse:
        campaign = self.repo.get_campaign(campaign_id)
        if not campaign:
            raise NotFoundError("Campaign not found.")
        if int(campaign.creator_id) != int(user.id) and not bool(user.is_admin):
            raise ForbiddenError("Only the campaign owner or an administrator may upload supporting documents.")

        validated = validate_upload_bytes(
            filename=filename,
            content_type=content_type,
            raw_bytes=raw_bytes,
        )
        storage_key = self.storage.save_bytes(campaign.id, validated.ext, validated.data)

        try:
            doc = self.repo.create_document(
                campaign_id=campaign.id,
                uploaded_by=user.id,
                original_filename=validated.safe_filename,
                storage_key=storage_key,
                mime_type=validated.mime_type,
                file_size_bytes=validated.file_size_bytes,
                sha256_hash=validated.sha256_hash,
            )
            self.repo.add_audit_log(
                actor_id=user.id,
                actor_role="admin" if user.is_admin else "owner",
                action="DOCUMENT_UPLOADED",
                entity_type="document",
                entity_id=doc.id,
                details={"campaign_id": campaign.id, "mime_type": validated.mime_type, "sha256": validated.sha256_hash},
            )
            self.repo.commit()
        except Exception:
            self.storage.delete(storage_key)
            raise

        dispatch_info = dispatcher.dispatch(doc.id)
        self.repo.refresh(doc)

        msg = (
            "Document uploaded privately and OCR processing queued."
            if dispatch_info["dispatched"]
            else "Document uploaded privately in pending state (worker queue offline; ready for retry or admin processing)."
        )
        return DocumentUploadResponse(
            document_id=doc.id,
            campaign_id=doc.campaign_id,
            original_filename=doc.original_filename,
            mime_type=doc.mime_type,
            file_size_bytes=doc.file_size_bytes,
            sha256_hash=doc.sha256_hash,
            ocr_status=doc.ocr_status,
            queue_status=str(dispatch_info["queue_status"]),
            task_id=dispatch_info.get("task_id"),
            message=msg,
        )

    def process_document(
        self,
        document_id: int,
        *,
        actor_id: int | None = None,
        ocr_fn: Callable[[Image.Image], tuple[str, float]] | None = None,
    ) -> DocumentFindingRead:
        doc = self.repo.get_document(document_id)
        if not doc:
            raise NotFoundError("Document not found.")
        campaign = self.repo.get_campaign(doc.campaign_id)
        if not campaign:
            raise NotFoundError("Parent campaign not found.")

        doc.ocr_status = "processing"
        self.repo.commit()

        goal_inr = float(cur_helper.to_inr(float(campaign.goal_amount), campaign.currency))
        ext = Path(doc.original_filename).suffix.lower() or (
            ".pdf" if doc.mime_type == "application/pdf" else ".png"
        )

        parsed: dict[str, Any] | None = None
        try:
            raw_bytes = self.storage.read_bytes(doc.storage_key)
            raw_result = extract_document_content(
                raw_bytes=raw_bytes,
                ext=ext,
                ocr_fn=ocr_fn or self.ocr_fn,
            )
            parsed = parse_structured_fields(
                extracted_text=raw_result.get("text") or "",
                confidence_score=float(raw_result.get("confidence") or 0.0),
                campaign_goal_inr=goal_inr,
            )
            extra_note = raw_result.get("note")
            combined_notes = parsed["mismatch_notes"]
            if extra_note and extra_note not in combined_notes:
                combined_notes = f"{extra_note} {combined_notes}".strip()

            finding = self.repo.create_finding(
                document_id=doc.id,
                campaign_id=doc.campaign_id,
                extracted_text=parsed["extracted_text"],
                extracted_amount=Decimal(f"{parsed['extracted_amount']:.2f}")
                if parsed["extracted_amount"] is not None
                else None,
                extracted_currency=parsed["extracted_currency"],
                extracted_date=parsed["extracted_date"],
                issuer_name=parsed["issuer_name"],
                confidence_score=parsed["confidence_score"],
                mismatch_flagged=bool(parsed["mismatch_flagged"]),
                mismatch_notes=combined_notes,
                review_status=str(parsed["review_status"]),
            )
            doc.ocr_status = "completed"
            self.repo.add_audit_log(
                actor_id=actor_id,
                actor_role="admin" if actor_id else "worker",
                action="DOCUMENT_OCR_PROCESSED",
                entity_type="document_finding",
                entity_id=finding.id,
                details={
                    "document_id": doc.id,
                    "confidence_score": parsed["confidence_score"],
                    "mismatch_flagged": bool(parsed["mismatch_flagged"]),
                },
            )
            self.repo.commit()
            if parsed and parsed["extracted_text"].strip():
                try:
                    from ..schemas.rag import RagIndexRequest
                    from .rag_service import RagService

                    RagService(self.repo.db).index_campaign_documents(
                        payload=RagIndexRequest(campaign_id=doc.campaign_id, embedding_mode="local"),
                        admin_user=None,
                    )
                except Exception as idx_exc:
                    logger.warning(
                        "auto_rag_index_skipped campaign_id=%s document_id=%s error_type=%s",
                        doc.campaign_id,
                        doc.id,
                        type(idx_exc).__name__,
                    )
            return DocumentFindingRead(
                id=finding.id,
                document_id=finding.document_id,
                campaign_id=finding.campaign_id,
                extracted_text=finding.extracted_text,
                extracted_amount=float(finding.extracted_amount) if finding.extracted_amount is not None else None,
                extracted_currency=finding.extracted_currency,
                extracted_date=finding.extracted_date,
                issuer_name=finding.issuer_name,
                confidence_score=finding.confidence_score,
                mismatch_flagged=bool(finding.mismatch_flagged),
                mismatch_notes=finding.mismatch_notes,
                review_status=finding.review_status,
                reviewed_by=finding.reviewed_by,
                reviewed_at=finding.reviewed_at,
                created_at=finding.created_at,
            )
        except Exception:
            doc.ocr_status = "failed"
            finding = self.repo.create_finding(
                document_id=doc.id,
                campaign_id=doc.campaign_id,
                extracted_text="",
                extracted_amount=None,
                extracted_currency=None,
                extracted_date=None,
                issuer_name=None,
                confidence_score=0.0,
                mismatch_flagged=False,
                mismatch_notes="Extraction failed safely; manual admin document review required.",
                review_status="uncertain",
            )
            self.repo.commit()
            if parsed and parsed["extracted_text"].strip():
                try:
                    from ..schemas.rag import RagIndexRequest
                    from .rag_service import RagService

                    RagService(self.repo.db).index_campaign_documents(
                        payload=RagIndexRequest(campaign_id=doc.campaign_id, embedding_mode="local"),
                        admin_user=None,
                    )
                except Exception as idx_exc:
                    logger.warning(
                        "auto_rag_index_skipped campaign_id=%s document_id=%s error_type=%s",
                        doc.campaign_id,
                        doc.id,
                        type(idx_exc).__name__,
                    )
            return DocumentFindingRead(
                id=finding.id,
                document_id=finding.document_id,
                campaign_id=finding.campaign_id,
                extracted_text="",
                extracted_amount=None,
                extracted_currency=None,
                extracted_date=None,
                issuer_name=None,
                confidence_score=0.0,
                mismatch_flagged=False,
                mismatch_notes=finding.mismatch_notes,
                review_status=finding.review_status,
                created_at=finding.created_at,
            )

    def list_campaign_documents(self, campaign_id: int, user: User) -> DocumentListResponse:
        campaign = self.repo.get_campaign(campaign_id)
        if not campaign:
            raise NotFoundError("Campaign not found.")
        if int(campaign.creator_id) != int(user.id) and not bool(user.is_admin):
            raise ForbiddenError("Private campaign documents are restricted to the owner or administrators.")

        docs = self.repo.list_documents_by_campaign(campaign_id)
        items: list[DocumentSummary] = []
        for doc in docs:
            latest = self.repo.get_latest_finding(doc.id)
            finding_dto = None
            if latest:
                if bool(user.is_admin):
                    finding_dto = DocumentFindingRead(
                        id=latest.id,
                        document_id=latest.document_id,
                        campaign_id=latest.campaign_id,
                        extracted_text=latest.extracted_text,
                        extracted_amount=float(latest.extracted_amount)
                        if latest.extracted_amount is not None
                        else None,
                        extracted_currency=latest.extracted_currency,
                        extracted_date=latest.extracted_date,
                        issuer_name=latest.issuer_name,
                        confidence_score=latest.confidence_score,
                        mismatch_flagged=bool(latest.mismatch_flagged),
                        mismatch_notes=latest.mismatch_notes,
                        review_status=latest.review_status,
                        reviewed_by=latest.reviewed_by,
                        reviewed_at=latest.reviewed_at,
                        created_at=latest.created_at,
                    )
                else:
                    # Owners see extracted metadata summary & status; raw OCR text & internal notes stay admin-scoped.
                    finding_dto = DocumentFindingRead(
                        id=latest.id,
                        document_id=latest.document_id,
                        campaign_id=latest.campaign_id,
                        extracted_text=None,
                        extracted_amount=float(latest.extracted_amount)
                        if latest.extracted_amount is not None
                        else None,
                        extracted_currency=latest.extracted_currency,
                        extracted_date=latest.extracted_date,
                        issuer_name=latest.issuer_name,
                        confidence_score=latest.confidence_score,
                        mismatch_flagged=False,
                        mismatch_notes=None,
                        review_status=latest.review_status,
                        created_at=latest.created_at,
                    )
            items.append(
                DocumentSummary(
                    id=doc.id,
                    campaign_id=doc.campaign_id,
                    uploaded_by=doc.uploaded_by,
                    original_filename=doc.original_filename,
                    mime_type=doc.mime_type,
                    file_size_bytes=doc.file_size_bytes,
                    sha256_hash=doc.sha256_hash,
                    ocr_status=doc.ocr_status,
                    created_at=doc.created_at,
                    latest_finding=finding_dto,
                )
            )
        return DocumentListResponse(campaign_id=campaign.id, count=len(items), items=items)

    def download_document(self, document_id: int, user: User) -> tuple[str, str, bytes]:
        doc = self.repo.get_document(document_id)
        if not doc:
            raise NotFoundError("Document not found.")
        campaign = self.repo.get_campaign(doc.campaign_id)
        is_owner = int(doc.uploaded_by) == int(user.id) or (
            campaign is not None and int(campaign.creator_id) == int(user.id)
        )
        if not (bool(user.is_admin) or is_owner):
            raise ForbiddenError("You are not authorized to access this private document.")
        raw = self.storage.read_bytes(doc.storage_key)
        return doc.original_filename, doc.mime_type, raw

    def review_finding(
        self,
        *,
        finding_id: int,
        payload: DocumentFindingReviewRequest,
        admin_user: User,
    ) -> DocumentFindingReviewResponse:
        finding = self.repo.get_finding(finding_id)
        if not finding:
            raise NotFoundError("Document finding not found.")

        now = datetime.now(timezone.utc)
        finding.review_status = payload.decision
        finding.mismatch_flagged = payload.decision == "confirmed_mismatch"
        finding.reviewed_by = admin_user.id
        finding.reviewed_at = now
        if payload.notes:
            prefix = f"{finding.mismatch_notes} | " if finding.mismatch_notes else ""
            finding.mismatch_notes = f"{prefix}Admin note: {payload.notes}"

        self.repo.add_audit_log(
            actor_id=admin_user.id,
            actor_role="admin",
            action="ADMIN_DOCUMENT_FINDING_REVIEWED",
            entity_type="document_finding",
            entity_id=finding.id,
            details={"decision": payload.decision, "notes": payload.notes},
        )
        self.repo.commit()
        return DocumentFindingReviewResponse(
            finding_id=finding.id,
            document_id=finding.document_id,
            campaign_id=finding.campaign_id,
            review_status=finding.review_status,
            mismatch_flagged=bool(finding.mismatch_flagged),
            reviewed_by=admin_user.id,
            notes=payload.notes,
            message=f"Document finding #{finding.id} marked as {finding.review_status}.",
        )
