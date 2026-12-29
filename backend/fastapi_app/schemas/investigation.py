"""Pydantic schemas for LangGraph campaign investigation drafts and human decisions."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class EvidenceItemSchema(BaseModel):
    source_type: str
    source_ref: str
    title: str
    finding: str
    confidence_or_calibration_note: str
    flagged: bool = False


class InvestigationRunRequest(BaseModel):
    campaign_id: int = Field(..., ge=1)
    question: str = Field(
        default="Aggregate campaign details, donations, ML/graph anomalies, and document evidence for human review.",
        min_length=3,
        max_length=500,
    )
    use_llm_synthesis: bool = False


class InvestigationDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected", "needs_info"]
    decision_notes: str | None = Field(default=None, max_length=1000)


class InvestigationRead(BaseModel):
    id: int
    campaign_id: int
    requested_by: int | None
    status: str
    summary: str | None
    evidence_items: list[EvidenceItemSchema]
    open_questions: list[str]
    uncertainty_notes: str | None
    human_decision: str
    decision_notes: str | None
    decided_by: int | None
    created_at: datetime | None = None
    decided_at: datetime | None = None
    step_trace: list[str] = Field(default_factory=list)
    route_branch: str | None = None
    untrusted_directive_detected: bool = False
    used_llm_synthesis: bool = False
    human_review_required: Literal[True] = True
    disclaimer: str = (
        "LangGraph investigation uses read-only tools only; final campaign and user decisions belong exclusively to human administrators."
    )


class InvestigationListResponse(BaseModel):
    count: int
    items: list[InvestigationRead]


class InvestigationClearResponse(BaseModel):
    message: str
    investigation_id: int
    campaign_id: int
