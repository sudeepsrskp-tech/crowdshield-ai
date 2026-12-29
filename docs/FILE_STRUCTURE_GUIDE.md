# FILE_STRUCTURE_GUIDE — CrowdShield AI Repository Guide

A beginner-friendly map explaining the exact responsibility of each folder and file across the existing application (**Flask + MySQL + React**) and the new incremental **CrowdShield AI** FastAPI backend (`backend/fastapi_app/`).

---

## 1. Root Layout

| Path | Role |
|---|---|
| `backend/` | Python API servers (existing Flask v1 + parallel FastAPI v2), ML model, blockchain wrapper, SQL schema, and tests |
| `frontend/` | React 18 + Vite UI with incremental TypeScript, Tailwind CSS, typed API services, and DOM tests |
| `docs/` | Engineering architecture docs, PRD, learning roadmap, API inventory, database notes, and daily progress log |

---

## 2. Parallel FastAPI v2 Package (`backend/fastapi_app/`)

Built in **Phase 4** using the `Router → Pydantic Schema → Service → Repository` layered pattern:

| File | Layer | Responsibility |
|---|---|---|
| `backend/fastapi_app/__init__.py` | Package Setup | Ensures `backend/` is on `sys.path` so shared config, DB, and currency modules import cleanly from any CWD |
| `backend/fastapi_app/main.py` | Application Entry | Creates the FastAPI app (`create_fastapi_app()`), configures CORS, attaches logging middleware, registers error handlers, and mounts `/api/v2` routers + `/docs` |
| `backend/fastapi_app/core/config.py` | Core Config | Builds immutable public-safe `FastAPISettings` from `backend/config.py` (keeps secret keys excluded from responses) |
| `backend/fastapi_app/core/logging_config.py` | Core Logging | Configures `"crowdshield.fastapi"` logger and attaches request-ID + response latency middleware without logging credentials |
| `backend/fastapi_app/core/errors.py` | Core Errors | Maps typed domain exceptions (`401`, `403`, `404`, `400`, `503`) and validation/unexpected errors into consistent JSON `{error, code, request_id}` |
| `backend/fastapi_app/core/security.py` | Core Security | Salted `scrypt` password hashing (`Werkzeug`) and `PyJWT` (`HS256`) token creation/verification |
| `backend/fastapi_app/core/gateway_adapter.py` | Gateway Bridge | Isolates Razorpay REST API calls vs. local ORM `SandboxPayment` demo simulation |
| `backend/fastapi_app/core/dependencies.py` | Core DI & Guards | Defines `CurrentActor`, Bearer JWT verification, `require_live_user`, `require_live_admin`, `reject_sensitive_payment_body`, and repo/service factories |
| `backend/fastapi_app/db/base.py` | Database Base | Shared SQLAlchemy `DeclarativeBase` and constraint naming convention (`ix_`, `uq_`, `ck_`, `fk_`, `pk_`) |
| `backend/fastapi_app/db/session.py` | Database Session | Engine factory (`pool_pre_ping`, SQLite FK pragma for tests) and `get_db()` transactional session generator |
| `backend/fastapi_app/db/models.py` | ORM Models | 17 SQLAlchemy 2.0 models (10 migrated core tables + `documents`, `document_findings`, `document_chunks`, `risk_assessments`, `investigations`, `audit_logs`, `blockchain_records`) |
| `backend/alembic.ini` & `backend/migrations/` | Migrations | Versioned Alembic migration environment + `0001_initial_crowdshield_schema.py` & `0002_add_user_token_version.py` upgrade/downgrade scripts |
| `backend/fastapi_app/schemas/auth.py` | Schema Layer | Pydantic v2 auth contracts (`RegisterRequest`, `LoginRequest`, `UserPublic`, `LoginSuccessResponse`, `LoginUncertainResponse`, `ProfileUpdateRequest`, `PasswordChangeRequest`) |
| `backend/fastapi_app/schemas/common.py` | Schema Layer | Shared response models (`HealthResponse`) |
| `backend/fastapi_app/documents/` | Upload & OCR Layer | Strict size/MIME/magic-byte validator, traversal-safe `PrivateStorage`, `pypdf`/Tesseract extraction, structured field comparison & injection guard |
| `backend/fastapi_app/llm/` | LLM Layer | Token estimation & truncation, `<untrusted_evidence>` delimiter sanitization, read-only tool schemas, bounded OpenAI/Gemini/Ollama JSON client & embeddings |
| `backend/fastapi_app/rag/` | RAG Layer | Token-bounded overlapping chunker, deterministic `local-hash-384` / API embedder, and synthetic Hit@K + MRR retrieval evaluator |
| `backend/fastapi_app/agents/` | Agent Layer | Allow-listed read-only investigation tools and `langgraph` `StateGraph` + `MemorySaver` triage workflow |
| `backend/fastapi_app/blockchain/` | Blockchain Layer | Read-only Ethereum Sepolia RPC lookup & `DonationStored` ABI receipt verifier (`SepoliaVerifier`) |
| `backend/fastapi_app/workers/` | Worker Layer | Celery + Redis async worker (`process_document_ocr_task`) with graceful offline `queued_retry` degradation |
| `backend/fastapi_app/ml/` | ML & Graph Layer | Validated 6-feature INR preprocessing, leakage-free Isolation Forest v2 (`iforest-v2-inr-6f`), trainer CLI & NetworkX relationship graph analyzer |
| `backend/fastapi_app/schemas/campaign.py` | Schema Layer | Pydantic v2 validation (`CampaignCreate`, `CampaignUpdate`, `CampaignRead`, `CampaignRejectRequest`, INR display helpers) |
| `backend/fastapi_app/schemas/risk.py` | Schema Layer | ML v2 status/score responses, NetworkX campaign graph leads, and human risk-event review schemas |
| `backend/fastapi_app/schemas/document.py` | Schema Layer | Private upload response, OCR finding DTOs, and admin review schemas |
| `backend/fastapi_app/schemas/llm.py` | Schema Layer | LLM provider status, structured `CampaignBriefingOutput`, and embedding preview contracts |
| `backend/fastapi_app/schemas/rag.py` | Schema Layer | RAG indexing, similarity search citations, grounded Q&A outputs (`cited_chunk_ids`, `human_review_required`), and Hit@K/MRR eval contracts |
| `backend/fastapi_app/schemas/investigation.py` | Schema Layer | Investigation run requests, structured evidence items, draft reports, and human decision payloads |
| `backend/fastapi_app/schemas/blockchain.py` | Schema Layer | Sepolia config status, record registration, decoded `DonationStored` event & verification response schemas |
| `backend/fastapi_app/schemas/payment.py` | Schema Layer | INR checkout order, verify, sandbox simulate, cancel/failure, refund, and transaction list contracts |
| `backend/fastapi_app/schemas/donation.py` | Schema Layer | Signature-gated donation completion, donor history, analytics stats, and blockchain reference schemas |
| `backend/fastapi_app/repositories/auth_repo.py` | Repository Layer | SQLAlchemy ORM queries for users, keystroke baselines/logs, login blocks, notifications, and audit logs |
| `backend/fastapi_app/repositories/campaign_repo.py` | Repository Layer | Parameterized legacy MySQL campaign queries via `db.query_db` (Phase 4 bridge) |
| `backend/fastapi_app/repositories/campaign_orm_repo.py` | Repository Layer | SQLAlchemy ORM campaign CRUD, creator lists, edit velocity risk signals, and admin approval/rejection |
| `backend/fastapi_app/repositories/payment_repo.py` | Repository Layer | `FOR UPDATE` row locking for campaigns, payment orders, donations, behavioral risk signals, and webhook deduplication |
| `backend/fastapi_app/repositories/document_repo.py` | Repository Layer | SQLAlchemy ORM persistence for `documents`, `document_findings`, and document audit trails |
| `backend/fastapi_app/repositories/rag_repo.py` | Repository Layer | Campaign-isolated `document_chunks` CRUD and PostgreSQL `pgvector` `<=>` / SQLite cosine similarity search |
| `backend/fastapi_app/repositories/investigation_repo.py` | Repository Layer | SQLAlchemy persistence for `investigations` cases and immutable audit trail entries |
| `backend/fastapi_app/repositories/blockchain_repo.py` | Repository Layer | SQLAlchemy persistence and status tracking for `blockchain_records` |
| `backend/fastapi_app/services/auth_service.py` | Service Layer | Registration, password+PoW+biometric verification, 3-attempt/6h lockouts, JWT rotation, and admin unblock logic |
| `backend/fastapi_app/services/campaign_service.py` | Service Layer | Campaign visibility, CRUD, admin review, INR conversions (`backend/currency.py`), and velocity risk checks |
| `backend/fastapi_app/services/payment_service.py` | Service Layer | INR order creation in paise, HMAC signature + provider verification, idempotent crediting, ML/fraud scoring, refunds & webhooks |
| `backend/fastapi_app/services/risk_service.py` | Service Layer | Admin ML scoring, NetworkX relationship graphs, stored `RiskAssessment` inspection, and final human risk reviews |
| `backend/fastapi_app/services/document_service.py` | Service Layer | Owner/Admin upload & private download authorization, async OCR orchestration, and admin document finding review |
| `backend/fastapi_app/services/llm_service.py` | Service Layer | Admin evidence briefing builder with context budgets, injection flagging, and audit logs |
| `backend/fastapi_app/services/rag_service.py` | Service Layer | Campaign document chunking/indexing, relevance-threshold abstention, citation validation, injection defense & retrieval eval |
| `backend/fastapi_app/services/investigation_service.py` | Service Layer | Executes bounded LangGraph investigations, stores `draft_ready` cases, and records explicit human admin sign-offs |
| `backend/fastapi_app/services/blockchain_service.py` | Service Layer | Public/creator/admin blockchain record authorization, read-only RPC verification & mismatch auditing |
| `backend/fastapi_app/routers/health.py` | Router Layer | Exposes `GET /api/v2/health` |
| `backend/fastapi_app/routers/auth.py` | Router Layer | Exposes `/api/v2/auth/*` (`config`, `register`, `login`, `me`, `profile`, `password`, `admin/users/{user_id}/unblock`) |
| `backend/fastapi_app/routers/campaigns.py` | Router Layer | Exposes `/api/v2/campaigns/*` (browse, `mine`, detail, create, update, delete) and `/api/v2/admin/campaigns/{id}/approve\|reject` |
| `backend/fastapi_app/routers/donations.py` | Router Layer | Exposes signature-gated `POST /api/v2/campaigns/{id}/donate`, `GET /api/v2/donations/mine`, `GET /api/v2/donations/stats` |
| `backend/fastapi_app/routers/payments.py` | Router Layer | Exposes `/api/v2/payments/*` (`config`, `create-order`, `verify`, `sandbox/simulate`, `cancel`, `failure`, `mine`, `{id}/sync`, `webhook`) and admin refund |
| `backend/fastapi_app/routers/risk.py` | Router Layer | Exposes admin-only `/api/v2/admin/ml/*`, `/api/v2/admin/campaigns/{id}/graph-risk`, and `/api/v2/admin/risk-events/{id}/review` |
| `backend/fastapi_app/routers/documents.py` | Router Layer | Exposes private document upload/list/download (`202`/`200`), admin OCR trigger, and finding review endpoints |
| `backend/fastapi_app/routers/llm.py` | Router Layer | Exposes admin-only `/api/v2/admin/llm/status`, `/briefing`, and `/embed-preview` endpoints |
| `backend/fastapi_app/routers/rag.py` | Router Layer | Exposes admin-only `/api/v2/admin/rag/index`, `/search`, `/query`, and `/eval` endpoints |
| `backend/fastapi_app/routers/investigations.py` | Router Layer | Exposes admin-only `/api/v2/admin/investigations/run`, list/detail, and `/{id}/decision` endpoints |
| `backend/fastapi_app/routers/blockchain.py` | Router Layer | Exposes public `/api/v2/blockchain/status`, campaign receipt listings, and admin verification endpoints |

---

## 3. Coexisting Legacy Backend & Tests (`backend/`)

| Path | Role |
|---|---|
| `backend/app.py`, `backend/routes/*.py` | Existing working Flask v1 API (`http://localhost:5000`) kept green during migration |
| `backend/config.py`, `backend/db.py`, `backend/currency.py` | Shared environment config, PyMySQL helper, and explicit INR/USD conversion helpers |
| `backend/tests/test_api.py` | Existing 51 automated Flask, keystroke/PoW, INR currency, gateway, and fraud-risk tests |
| `backend/tests/test_fastapi_phase4.py` | FastAPI Phase 4 `TestClient` suite verifying DI, Pydantic `422`, RBAC `401`/`403`, error handling `503`, and parameterized SQL filters |
| `backend/tests/test_database_phase5.py` | Phase 5 suite verifying all 17 ORM models, PostgreSQL dialect DDL (`VECTOR(384)`/`JSONB`), FK/CHECK constraints, transaction rollbacks, and Alembic upgrade/downgrade roundtrips |
| `backend/tests/test_auth_phase6.py` | Phase 6 integration suite verifying `0002` migration, `PyJWT` lifecycle, PoW + keystroke biometrics, 3-attempt/6h lockouts, password-change revocation, and RBAC abuse checks |
| `backend/tests/test_payments_phase7.py` | Phase 7 integration suite verifying campaign CRUD/admin review, INR order creation, HMAC verification, idempotency, `FOR UPDATE` goal protection, USD preservation, webhooks & refunds |
| `backend/tests/test_ml_graph_phase8.py` | Phase 8 suite verifying PII-free feature validation, holdout evaluation (`Precision`/`Recall`/`PR-AUC`), NetworkX graph signals, and human risk-event review RBAC |
| `backend/tests/test_documents_phase9.py` | Phase 9 suite verifying magic-byte/size/corrupt upload rejection, traversal-safe private storage, Celery eager/offline OCR, prompt injection defense & admin review |
| `backend/tests/test_llm_phase10.py` | Phase 10 suite verifying unconfigured `503` honesty, token truncation, delimiter escaping, structured JSON parsing, Gemini header auth, timeouts & embeddings |
| `backend/tests/test_rag_phase11.py` | Phase 11 suite verifying token-bounded overlapping chunking, PostgreSQL `pgvector` dialect SQL, campaign isolation, irrelevant query abstention, fake citation rejection, injection/conflict handling & Hit@K/MRR eval |
| `backend/tests/test_agent_phase12.py` | Phase 12 suite verifying allow-listed read-only tools, PII omission, all 3 conditional LangGraph routing branches, prompt-injection safety, optional bounded LLM synthesis, RBAC & HITL decisions |
| `backend/tests/test_blockchain_phase13.py` | Phase 13 suite verifying secret non-exposure, real Web3 ABI event log encoding/decoding, mismatch/revert/pending handling, `503` unconfigured RPC, RBAC & `blockchain_records` persistence |
| `backend/tests/test_security_phase15.py` | Phase 15 cross-stack security suite verifying defensive HTTP headers, secret-free logs, bounded uploads/path traversal, 21-route admin RBAC abuse matrix, and CORS allow-list |
| `backend/tests/test_docker_phase16.py` | Phase 16 static validation tests verifying `docker-compose.yml` service graph, `pgvector` + Redis + Alembic + shared private volume wiring, non-root `Dockerfile`, `.dockerignore` hygiene & Nginx SPA headers |
| `backend/tests/test_ci_ops_phase17.py` | Phase 17 verification of `/api/v2/health/ready` (`200`/`503`), `JsonLogFormatter`, and gated `.github/workflows/ci.yml` jobs |
| `docker-compose.yml`, `.env.docker.example`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `.github/workflows/ci.yml` | Container orchestration, placeholder env template, multi-stage SPA build, non-root backend runtime with Tesseract OCR, and automated CI pipeline |

---

## 4. Frontend Structure (`frontend/src/`)

| Path | Role |
|---|---|
| `frontend/src/types/api.ts` | Shared TypeScript interfaces and literal unions matching Flask/legacy API responses |
| `frontend/src/types/v2.ts` | Strict TypeScript contracts mirroring FastAPI v2 Phases 8–13 JSON schemas |
| `frontend/src/services/campaignService.ts` | Typed Axios API service functions separated from JSX UI components |
| `frontend/src/services/v2Api.ts` | Dedicated Axios instance targeting `VITE_V2_API_BASE` (`http://localhost:8000`) with Bearer JWT header interceptor |
| `frontend/src/services/v2AdminService.ts` | Typed service wrappers for FastAPI v2 PoW admin login, ML/graph, OCR, RAG, LangGraph, and Sepolia verification |
| `frontend/src/components/StateView.tsx` | Accessible reusable `LoadingState`, `EmptyState`, and `ErrorState` UI primitives |
| `frontend/src/components/InvestigationWorkbench.tsx` | Unified TypeScript admin investigation console keeping all human decisions explicit |
| `frontend/src/pages/AdminInvestigations.tsx` | Dedicated `/admin/investigations` TypeScript route backed by `<AdminRoute>` |
| `docs/DEPLOYMENT_GUIDE.md` & `docs/RUNBOOK.md` | Production deployment checklist, migration backup/rollback commands, troubleshooting & local Windows runbook |
| `docs/INTERVIEW_AND_DEMO_GUIDE.md` | 6-minute synthetic demo script, 10 deep CrowdShield AI interview Q&As & Handbook §14 audit checklist |
| `frontend/src/pages/*.jsx` | Existing React pages (including `AdminPanel.jsx` hosting the `'AI Investigation'` tab) |
