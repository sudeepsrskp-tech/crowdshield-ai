"""SQLAlchemy ORM repository for private documents, OCR findings, and review audits."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import AuditLog, Campaign, Document, DocumentFinding


class DocumentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_campaign(self, campaign_id: int) -> Campaign | None:
        return self.db.get(Campaign, campaign_id)

    def get_document(self, document_id: int) -> Document | None:
        return self.db.get(Document, document_id)

    def list_documents_by_campaign(self, campaign_id: int) -> list[Document]:
        stmt = (
            select(Document)
            .where(Document.campaign_id == campaign_id)
            .order_by(Document.created_at.desc(), Document.id.desc())
        )
        return list(self.db.scalars(stmt))

    def get_latest_finding(self, document_id: int) -> DocumentFinding | None:
        stmt = (
            select(DocumentFinding)
            .where(DocumentFinding.document_id == document_id)
            .order_by(DocumentFinding.id.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def get_finding(self, finding_id: int) -> DocumentFinding | None:
        return self.db.get(DocumentFinding, finding_id)

    def create_document(
        self,
        *,
        campaign_id: int,
        uploaded_by: int,
        original_filename: str,
        storage_key: str,
        mime_type: str,
        file_size_bytes: int,
        sha256_hash: str,
    ) -> Document:
        doc = Document(
            campaign_id=campaign_id,
            uploaded_by=uploaded_by,
            original_filename=original_filename,
            storage_key=storage_key,
            mime_type=mime_type,
            file_size_bytes=file_size_bytes,
            sha256_hash=sha256_hash,
            ocr_status="pending",
        )
        self.db.add(doc)
        self.db.flush()
        return doc

    def create_finding(
        self,
        *,
        document_id: int,
        campaign_id: int,
        extracted_text: str,
        extracted_amount: float | None,
        extracted_currency: str | None,
        extracted_date: str | None,
        issuer_name: str | None,
        confidence_score: float | None,
        mismatch_flagged: bool,
        mismatch_notes: str | None,
        review_status: str,
    ) -> DocumentFinding:
        finding = DocumentFinding(
            document_id=document_id,
            campaign_id=campaign_id,
            extracted_text=extracted_text,
            extracted_amount=extracted_amount,
            extracted_currency=extracted_currency,
            extracted_date=extracted_date,
            issuer_name=issuer_name,
            confidence_score=confidence_score,
            mismatch_flagged=mismatch_flagged,
            mismatch_notes=mismatch_notes,
            review_status=review_status,
        )
        self.db.add(finding)
        self.db.flush()
        return finding

    def add_audit_log(
        self,
        *,
        actor_id: int | None,
        actor_role: str,
        action: str,
        entity_type: str,
        entity_id: int | None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details_json=details,
        )
        self.db.add(entry)
        self.db.flush()
        return entry

    def commit(self) -> None:
        self.db.commit()

    def refresh(self, obj: Any) -> None:
        self.db.refresh(obj)
