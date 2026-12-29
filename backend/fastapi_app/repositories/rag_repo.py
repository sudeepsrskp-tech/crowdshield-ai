"""SQLAlchemy + pgvector repository for campaign-isolated RAG document chunks."""

from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import cast, delete, func, select
from sqlalchemy.orm import Session

from ..db.models import AuditLog, Campaign, Document, DocumentChunk, DocumentFinding
from ..rag.embedder import cosine_similarity


class RagRepository:
    """Stores and retrieves campaign-authorized document chunks cleanly on PostgreSQL or SQLite."""

    def __init__(self, db: Session):
        self.db = db

    def get_campaign(self, campaign_id: int) -> Campaign | None:
        return self.db.get(Campaign, campaign_id)

    def list_documents_with_latest_finding(
        self,
        campaign_id: int,
    ) -> list[tuple[Document, DocumentFinding | None]]:
        docs = list(
            self.db.scalars(
                select(Document)
                .where(Document.campaign_id == campaign_id)
                .order_by(Document.id.asc())
            )
        )
        results: list[tuple[Document, DocumentFinding | None]] = []
        for doc in docs:
            latest = self.db.scalar(
                select(DocumentFinding)
                .where(DocumentFinding.document_id == doc.id)
                .order_by(DocumentFinding.id.desc())
                .limit(1)
            )
            results.append((doc, latest))
        return results

    def delete_document_chunks(self, document_id: int) -> None:
        """Remove stale indexed chunks when a document is unready or failed OCR."""
        self.db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))

    def count_index_coverage(self, campaign_id: int) -> tuple[int, int]:
        """Return (indexed_completed_docs, unindexed_completed_docs_with_text) for diagnostics."""
        doc_pairs = self.list_documents_with_latest_finding(campaign_id)
        if not doc_pairs:
            return 0, 0
        chunk_counts = dict(
            self.db.execute(
                select(DocumentChunk.document_id, func.count(DocumentChunk.id))
                .where(DocumentChunk.campaign_id == campaign_id)
                .group_by(DocumentChunk.document_id)
            ).all()
        )
        indexed_docs = 0
        unindexed_ready_docs = 0
        for doc, latest in doc_pairs:
            raw_text = latest.extracted_text.strip() if (latest and latest.extracted_text) else ""
            if doc.ocr_status != "completed" or not raw_text:
                continue
            if int(chunk_counts.get(doc.id, 0)) > 0:
                indexed_docs += 1
            else:
                unindexed_ready_docs += 1
        return indexed_docs, unindexed_ready_docs

    def replace_document_chunks(
        self,
        *,
        document_id: int,
        campaign_id: int,
        chunk_rows: list[dict[str, Any]],
    ) -> list[DocumentChunk]:
        """Atomically replace indexed chunks for a document to keep re-indexing idempotent."""
        self.db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        created: list[DocumentChunk] = []
        for item in chunk_rows:
            chunk = DocumentChunk(
                document_id=document_id,
                campaign_id=campaign_id,
                chunk_index=int(item["chunk_index"]),
                chunk_text=str(item["chunk_text"]),
                token_count=int(item["token_count"]),
                embedding=[float(v) for v in item["embedding"]],
            )
            self.db.add(chunk)
            created.append(chunk)
        self.db.flush()
        return created

    def build_pgvector_search_stmt(
        self,
        *,
        campaign_id: int,
        query_vector: list[float],
        limit: int = 8,
        allowed_doc_ids: set[int] | None = None,
    ):
        """Construct PostgreSQL pgvector cosine_distance SQLAlchemy query scoped by campaign_id."""
        distance_col = (
            cast(DocumentChunk.embedding, Vector(len(query_vector)))
            .cosine_distance(query_vector)
            .label("cosine_distance")
        )
        filters = [
            DocumentChunk.campaign_id == campaign_id,
            Document.ocr_status == "completed",
            DocumentChunk.embedding.is_not(None),
        ]
        if allowed_doc_ids is not None:
            filters.append(Document.id.in_(allowed_doc_ids))
        return (
            select(DocumentChunk, Document, distance_col)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(*filters)
            .order_by(distance_col.asc())
            .limit(max(1, int(limit)))
        )

    def search_campaign_chunks(
        self,
        *,
        campaign_id: int,
        query_vector: list[float],
        top_k: int = 4,
        only_confirmed_docs: bool = False,
    ) -> tuple[list[tuple[DocumentChunk, Document, str, float]], int]:
        """Retrieve top-K chunks strictly isolated to `campaign_id` using pgvector or Python cosine."""
        latest_status_by_doc: dict[int, str] = {}
        allowed_doc_ids: set[int] = set()

        for doc, latest in self.list_documents_with_latest_finding(campaign_id):
            if doc.ocr_status != "completed":
                continue
            status = latest.review_status if latest else "pending_review"
            latest_status_by_doc[doc.id] = status
            if only_confirmed_docs and status != "confirmed_match":
                continue
            allowed_doc_ids.add(doc.id)

        if not allowed_doc_ids:
            return [], 0

        dialect_name = self.db.bind.dialect.name if self.db.bind is not None else "sqlite"
        if dialect_name == "postgresql":
            stmt = self.build_pgvector_search_stmt(
                campaign_id=campaign_id,
                query_vector=query_vector,
                limit=top_k,
                allowed_doc_ids=allowed_doc_ids,
            )
            rows = list(self.db.execute(stmt).all())
            scored = [
                (
                    chunk,
                    doc,
                    latest_status_by_doc.get(doc.id, "pending_review"),
                    max(-1.0, min(1.0, 1.0 - float(dist))),
                )
                for chunk, doc, dist in rows
            ]
            total_searched = len(scored)
            return scored[:top_k], total_searched

        # SQLite fallback: enforce strict campaign_id + allowed_doc_ids in SQL first
        stmt = (
            select(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.campaign_id == campaign_id,
                Document.id.in_(allowed_doc_ids),
                Document.ocr_status == "completed",
            )
            .order_by(DocumentChunk.document_id.asc(), DocumentChunk.chunk_index.asc())
        )
        rows = list(self.db.execute(stmt).all())
        scored_py: list[tuple[DocumentChunk, Document, str, float]] = []
        for chunk, doc in rows:
            sim = cosine_similarity(query_vector, chunk.embedding)
            scored_py.append(
                (chunk, doc, latest_status_by_doc.get(doc.id, "pending_review"), round(sim, 6))
            )
        scored_py.sort(key=lambda item: item[3], reverse=True)
        return scored_py[:top_k], len(scored_py)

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
