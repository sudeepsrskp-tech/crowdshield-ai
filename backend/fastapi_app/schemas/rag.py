"""Pydantic schemas for RAG indexing, similarity retrieval, grounded Q&A & evaluation."""

from typing import Literal

from pydantic import BaseModel, Field


class RagIndexRequest(BaseModel):
    campaign_id: int = Field(..., ge=1)
    max_tokens_per_chunk: int = Field(default=160, ge=32, le=512)
    overlap_tokens: int = Field(default=30, ge=0, le=128)
    embedding_mode: Literal["local", "llm"] = "local"


class RagFailedDocumentDetail(BaseModel):
    """Non-sensitive summary of a document that could not be indexed into RAG."""

    document_id: int
    filename: str
    ocr_status: str
    reason: str


class RagIndexResponse(BaseModel):
    campaign_id: int
    documents_processed: int = 0
    documents_indexed: int
    chunks_created: int
    embeddings_generated: int = 0
    chunks_stored: int = 0
    embedding_backend: str
    skipped_unready_documents: int
    failed_documents: int = 0
    failed_document_details: list[RagFailedDocumentDetail] = Field(default_factory=list)
    untrusted_directive_chunks: int


class RetrievedChunkCitation(BaseModel):
    chunk_id: int
    document_id: int
    campaign_id: int
    original_filename: str
    chunk_index: int
    chunk_text: str
    similarity: float
    finding_review_status: str
    contains_untrusted_directive: bool = False


class RagSearchRequest(BaseModel):
    campaign_id: int = Field(..., ge=1)
    query: str = Field(..., min_length=2, max_length=500)
    top_k: int = Field(default=4, ge=1, le=12)
    min_similarity: float = Field(default=0.12, ge=-1.0, le=1.0)
    embedding_mode: Literal["local", "llm"] = "local"
    only_confirmed_docs: bool = False


class RagSearchResponse(BaseModel):
    campaign_id: int
    query: str
    embedding_backend: str
    total_chunks_searched: int
    indexed_documents_count: int = 0
    unindexed_completed_documents: int = 0
    status_note: str | None = None
    has_sufficient_evidence: bool
    citations: list[RetrievedChunkCitation]


class RagQueryRequest(BaseModel):
    campaign_id: int = Field(..., ge=1)
    question: str = Field(..., min_length=3, max_length=500)
    top_k: int = Field(default=4, ge=1, le=10)
    min_similarity: float = Field(default=0.12, ge=-1.0, le=1.0)
    embedding_mode: Literal["local", "llm"] = "local"
    only_confirmed_docs: bool = False


class RagQueryLLMOutput(BaseModel):
    """Strict structured JSON schema required from LLM when synthesizing retrieved chunks."""

    answer: str = Field(..., min_length=5, max_length=3000)
    cited_chunk_ids: list[int] = Field(default_factory=list)
    conflicting_claims: list[str] = Field(default_factory=list)
    missing_evidence_gaps: list[str] = Field(default_factory=list)
    contains_untrusted_directives: bool = False
    grounded: bool = True
    human_review_required: Literal[True] = True


class RagQueryResponse(BaseModel):
    campaign_id: int
    question: str
    embedding_backend: str
    llm_provider: str | None = None
    llm_model: str | None = None
    has_sufficient_evidence: bool
    citation_mismatch_detected: bool = False
    untrusted_directive_detected: bool = False
    answer: RagQueryLLMOutput
    citations: list[RetrievedChunkCitation]
    disclaimer: str = "RAG answers summarize authorized retrieved campaign evidence only; administrator review is final."


class RagEvalCaseResult(BaseModel):
    case_id: str
    expected_doc: str
    top_predicted_doc: str | None
    top_similarity: float
    rank: int | None
    hit: bool


class RagEvalReport(BaseModel):
    total_cases: int
    top_k: int
    hit_at_k: float
    mrr: float
    embedding_backend: str
    cases: list[RagEvalCaseResult]
