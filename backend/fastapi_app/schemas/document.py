"""Pydantic schemas for private document uploads, OCR findings, and admin review."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DocumentFindingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    campaign_id: int
    extracted_text: str | None = None
    extracted_amount: float | None = None
    extracted_currency: str | None = None
    extracted_date: str | None = None
    issuer_name: str | None = None
    confidence_score: float | None = None
    mismatch_flagged: bool
    mismatch_notes: str | None = None
    review_status: str
    reviewed_by: int | None = None
    reviewed_at: datetime | str | None = None
    created_at: datetime | str | None = None


class DocumentSummary(BaseModel):
    id: int
    campaign_id: int
    uploaded_by: int
    original_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    ocr_status: str
    created_at: datetime | str | None = None
    latest_finding: DocumentFindingRead | None = None


class DocumentUploadResponse(BaseModel):
    document_id: int
    campaign_id: int
    original_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    ocr_status: str
    queue_status: str
    task_id: str | None = None
    message: str


class DocumentListResponse(BaseModel):
    campaign_id: int
    count: int
    items: list[DocumentSummary]


class DocumentFindingReviewRequest(BaseModel):
    decision: Literal["confirmed_match", "confirmed_mismatch", "uncertain"]
    notes: str = Field(default="", max_length=500)


class DocumentFindingReviewResponse(BaseModel):
    finding_id: int
    document_id: int
    campaign_id: int
    review_status: str
    mismatch_flagged: bool
    reviewed_by: int
    notes: str
    message: str
