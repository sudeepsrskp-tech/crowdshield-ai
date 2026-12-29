# RAG_EXPLANATION — Grounded Evidence Retrieval in CrowdShield AI

## 1. Why Does CrowdShield AI Need RAG?
Uploading a 15-page hospital bill or 4 solar contractor PDFs directly into a single LLM prompt hits three real problems:
1. **Token overflow / high latency:** Long PDFs exceed `max_input_tokens` and get cut off blindly.
2. **Lost context:** Important clauses in page 12 disappear when only the first 800 characters fit.
3. **Lack of exact citations:** An admin reviewing a suspicious campaign needs to see *which exact paragraph and file* supports or contradicts a claim.

**RAG (Retrieval-Augmented Generation)** solves this in two stages: **index once** into small chunks + vectors, then **retrieve only the top relevant chunks** when an admin asks a question.

---

## 2. End-to-End Pipeline Architecture

```text
[1. Completed OCR Finding] (documents + document_findings)
       │
       ▼ chunk_text(max_tokens=160, overlap_tokens=30)
[2. Overlapping Safe Chunks] (</untrusted_evidence> escaped, injection scanned)
       │
       ▼ EmbedderService (384-d local-hash-384 or OpenAI/Gemini API)
[3. document_chunks Table] (pgvector VECTOR(384) on Postgres / JSON on SQLite)
       │
Admin Question ─► Embed Query ─► Campaign-Isolated Vector Search (WHERE campaign_id = :id)
       │
       ├──► Low similarity / 0 hits ──► Honest abstention ("No relevant evidence found")
       │
       └──► Top-K Chunks (<untrusted_evidence>) ─► BoundedLLMClient (structured JSON)
                                                         │
                                                         ▼ Server-Side Verifier
                                               • Reject fake/cross-campaign cited_chunk_ids
                                               • Force contains_untrusted_directives if injected
                                               • Keep human_review_required = true
                                               • Append ADMIN_RAG_QUERY_ANSWERED AuditLog
```

---

## 3. Core Concepts Explained Simply

| Concept | Role in CrowdShield AI | File |
|---|---|---|
| **Token-Bounded Chunking** | Splits extracted OCR text into overlapping chunks strictly `<= max_tokens` without cutting words or rupee numbers in half. | [chunker.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/rag/chunker.py) |
| **384-d Embeddings** | Converts text meaning into fixed `384`-number vectors (`local-hash-384` for offline determinism or external OpenAI/Gemini APIs). | [embedder.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/rag/embedder.py) |
| **pgvector Search & Isolation** | Uses PostgreSQL `<=>` (`cosine_distance`) strictly filtered by `campaign_id` and `ocr_status = 'completed'`, preventing Campaign B data from leaking into Campaign A. | [rag_repo.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/repositories/rag_repo.py) |
| **Citation Verification & Abstention** | Abstains cleanly when similarity is below `min_similarity`, and strips any LLM `cited_chunk_ids` not actually retrieved (`citation_mismatch_detected = True`, `grounded = False`). | [rag_service.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/services/rag_service.py) |
| **Retrieval Evaluation (Hit@K, MRR)** | Measures retrieval ranking quality automatically across a synthetic crowdfunding corpus (`GET /api/v2/admin/rag/eval`). | [evaluator.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/rag/evaluator.py) |

---

## 4. Security Boundaries (Non-Negotiable)
1. **No Cross-Campaign Data Leakage:** `search_campaign_chunks()` enforces `DocumentChunk.campaign_id == campaign_id` inside SQL *before* similarity ranking.
2. **Only Authorized Completed Documents:** `pending` / `failed` / empty OCR documents are skipped during indexing; `only_confirmed_docs=True` restricts retrieval further to `confirmed_match` findings.
3. **Prompt Injection Defense:** Every indexed chunk runs through `sanitize_untrusted_text()`, and `RagService.answer_campaign_question()` enforces `contains_untrusted_directives = True` server-side whenever malicious directives appear.
4. **Honest Failure vs. Hallucination:** Missing `LLM_API_KEY` returns `503 llm_not_configured` on `/query` when evidence synthesis is needed; irrelevant questions abstain honestly with `has_sufficient_evidence = False`.
