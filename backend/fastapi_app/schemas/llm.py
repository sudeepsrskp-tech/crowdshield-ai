"""Pydantic schemas for LLM provider status, structured evidence briefings, and embeddings."""

from typing import Literal

from pydantic import BaseModel, Field


class LLMStatusResponse(BaseModel):
    """Non-sensitive LLM configuration metadata (never leaks API keys)."""

    provider: str
    model: str
    embedding_model: str
    configured: bool
    temperature: float
    max_input_tokens: int
    max_output_tokens: int
    timeout_seconds: float
    configuration_message: str | None = None
    tool_schemas_defined: int = 2


class CampaignBriefingOutput(BaseModel):
    """Strict structured JSON schema required from any LLM response."""

    evidence_summary: str = Field(..., min_length=5, max_length=3000)
    cited_facts: list[str] = Field(default_factory=list)
    missing_evidence_gaps: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    recommended_admin_checks: list[str] = Field(default_factory=list)
    contains_untrusted_directives: bool = False
    grounded: bool = True
    human_review_required: Literal[True] = True


class CampaignBriefingRequest(BaseModel):
    campaign_id: int = Field(..., ge=1)
    question: str = Field(
        default="Summarize available evidence, missing proof documents, and verification questions.",
        min_length=3,
        max_length=500,
    )


class CampaignBriefingResponse(BaseModel):
    campaign_id: int
    provider: str
    model: str
    temperature: float
    prompt_tokens_estimated: int
    was_truncated: bool
    untrusted_directive_detected: bool
    briefing: CampaignBriefingOutput
    disclaimer: str = "AI briefing summarizes retrieved records only; administrator decision is final."


class EmbeddingPreviewRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


class EmbeddingPreviewResponse(BaseModel):
    provider: str
    model: str
    dimensions: int
    token_estimate: int
    vector_preview: list[float]
