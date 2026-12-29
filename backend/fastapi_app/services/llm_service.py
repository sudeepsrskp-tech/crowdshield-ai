"""Service orchestrating bounded LLM evidence briefings and embedding previews."""

from sqlalchemy.orm import Session

import currency as cur_helper

from ..core.errors import NotFoundError
from ..db.models import AuditLog, Campaign, User
from ..llm.client import BoundedLLMClient
from ..llm.prompts import build_campaign_briefing_messages, estimate_tokens
from ..repositories.document_repo import DocumentRepository
from ..schemas.llm import (
    CampaignBriefingOutput,
    CampaignBriefingRequest,
    CampaignBriefingResponse,
    EmbeddingPreviewRequest,
    EmbeddingPreviewResponse,
    LLMStatusResponse,
)
from ..schemas.rag import RagSearchRequest
from .rag_service import RagService


class LLMService:
    """Admin assistant service building grounded, prompt-injection-resistant LLM requests."""

    def __init__(self, db: Session, client: BoundedLLMClient | None = None):
        self.db = db
        self.client = client or BoundedLLMClient()
        self.doc_repo = DocumentRepository(db)

    def get_status(self) -> LLMStatusResponse:
        return self.client.get_status()

    def generate_campaign_briefing(
        self,
        *,
        payload: CampaignBriefingRequest,
        admin_user: User,
    ) -> CampaignBriefingResponse:
        campaign = self.db.get(Campaign, payload.campaign_id)
        if not campaign:
            raise NotFoundError("Campaign not found.")

        docs = self.doc_repo.list_documents_by_campaign(campaign.id)
        doc_summaries = []
        for doc in docs:
            latest = self.doc_repo.get_latest_finding(doc.id)
            doc_summaries.append(
                {
                    "original_filename": doc.original_filename,
                    "ocr_status": doc.ocr_status,
                    "extracted_text": latest.extracted_text if latest else "",
                    "extracted_amount": float(latest.extracted_amount)
                    if latest and latest.extracted_amount is not None
                    else None,
                    "extracted_currency": latest.extracted_currency if latest else None,
                    "confidence_score": latest.confidence_score if latest else None,
                    "review_status": latest.review_status if latest else "pending",
                }
            )

        rag_service = RagService(self.db, llm_client=self.client)
        rag_search = rag_service.search_campaign_evidence(
            RagSearchRequest(
                campaign_id=campaign.id,
                query=payload.question,
                top_k=6,
                min_similarity=0.12,
                embedding_mode="local",
            )
        )
        retrieved_chunks = [c.model_dump() for c in rag_search.citations]

        goal_inr = float(cur_helper.to_inr(float(campaign.goal_amount), campaign.currency))
        raised_inr = float(cur_helper.to_inr(float(campaign.current_amount), campaign.currency))

        prompt_bundle = build_campaign_briefing_messages(
            campaign_title=campaign.title,
            campaign_goal_inr=goal_inr,
            campaign_raised_inr=raised_inr,
            campaign_status=campaign.status,
            campaign_description=campaign.description,
            document_summaries=doc_summaries,
            question=payload.question,
            retrieved_chunks=retrieved_chunks,
            max_input_tokens=self.client.max_input_tokens,
        )

        briefing = self.client.complete_structured(
            system_prompt=prompt_bundle["system_prompt"],
            user_prompt=prompt_bundle["user_prompt"],
            schema_cls=CampaignBriefingOutput,
        )
        if prompt_bundle["untrusted_directive_detected"]:
            briefing.contains_untrusted_directives = True

        self.db.add(
            AuditLog(
                actor_id=admin_user.id,
                actor_role="admin",
                action="ADMIN_LLM_BRIEFING_GENERATED",
                entity_type="campaign",
                entity_id=campaign.id,
                details_json={
                    "provider": self.client.provider,
                    "model": self.client.model,
                    "tokens_estimated": prompt_bundle["token_estimate"],
                    "retrieved_chunks_count": len(retrieved_chunks),
                    "untrusted_directive_detected": prompt_bundle["untrusted_directive_detected"],
                },
            )
        )
        self.db.commit()

        return CampaignBriefingResponse(
            campaign_id=campaign.id,
            provider=self.client.provider,
            model=self.client.model,
            temperature=self.client.temperature,
            prompt_tokens_estimated=prompt_bundle["token_estimate"],
            was_truncated=bool(prompt_bundle["was_truncated"]),
            untrusted_directive_detected=bool(prompt_bundle["untrusted_directive_detected"]),
            briefing=briefing,
        )

    def preview_embedding(self, payload: EmbeddingPreviewRequest) -> EmbeddingPreviewResponse:
        vectors = self.client.embed_texts([payload.text])
        vec = vectors[0] if vectors else []
        return EmbeddingPreviewResponse(
            provider=self.client.provider,
            model=self.client.embedding_model,
            dimensions=len(vec),
            token_estimate=estimate_tokens(payload.text),
            vector_preview=[round(float(x), 6) for x in vec[:8]],
        )
