"""Celery task definitions for asynchronous document OCR extraction."""

from sqlalchemy.orm import sessionmaker

from ..db.session import create_engine_for_url, get_database_url
from ..documents.storage import PrivateStorage
from ..repositories.document_repo import DocumentRepository
from ..services.document_service import DocumentService
from .celery_app import celery_app


@celery_app.task(name="crowdshield.process_document_ocr", bind=True, max_retries=3)
def process_document_ocr_task(self, document_id: int) -> dict:
    """Extract PDF/image text and save structured DocumentFinding asynchronously."""
    engine = create_engine_for_url(get_database_url())
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        with session_factory() as db:
            service = DocumentService(repo=DocumentRepository(db), storage=PrivateStorage())
            finding = service.process_document(document_id=int(document_id))
            return {
                "document_id": int(document_id),
                "finding_id": finding.id,
                "review_status": finding.review_status,
                "confidence_score": finding.confidence_score,
            }
    finally:
        engine.dispose()
