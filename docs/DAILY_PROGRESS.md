# DAILY_PROGRESS — Sudeep's CrowdShield AI Engineering Log

## Session 1 — Phase 1: Existing Project Audit & Protection (2026-12-25)

### 1. What We Inspected & Learned
- Inspected the complete repository layout (`backend/` + `frontend/`) without altering application code.
- Mapped all 6 backend route blueprints, 10 existing MySQL tables in `backend/schema.sql`, the `IsolationForest` ML anomaly model (`ml_model.py` + `ml_model.pkl`), the INR/sandbox/Razorpay payment lifecycle, Keystroke/PoW auth flow, and `DonationStorage.sol` Sepolia integration.
- Observed Git working tree state (`main` branch with 29 modified tracked files and 11 untracked entries) and noted why committing a safe baseline + creating `feature/crowdshield-upgrade` protects working code.

### 2. Files Created (Documentation Only — No Code Modified)
- `docs/PROJECT_MAP.md`
- `docs/CURRENT_ARCHITECTURE.md`
- `docs/API_INVENTORY.md`
- `docs/DATABASE_NOTES.md`
- `docs/RUNBOOK.md`
- `docs/RISK_REGISTER.md`
- `docs/LEARNING_ROADMAP.md`
- `docs/DAILY_PROGRESS.md`

### 3. Commands Executed & Verified Outputs
- `git status; git branch -a; git log -n 5 --oneline` → confirmed `main` branch with uncommitted changes.
- `backend\myenv\Scripts\python.exe -m unittest discover -s backend\tests -v` → **51 tests passed** in `5.521s` (mocked DB/transport).
- `node --test tests/keystroke.test.mjs tests/login.test.mjs tests/requirements.test.mjs` → **15 tests passed** (`1088ms`).
- `npm run build` → Vite production bundle succeeded (`109 modules`).

### 4. Remaining Issues / Risks Noted
- Uncommitted baseline on `main` (needs backup commit + `feature/crowdshield-upgrade` branch).
- `web3` not currently installed in `backend/myenv/` even though listed in `backend/requirements.txt`.
- Backend tests mock MySQL queries rather than testing a real database transaction end-to-end.
- FastAPI, PostgreSQL/pgvector, TypeScript/Tailwind, Redis/Celery, OCR, RAG, and LangGraph are not implemented yet (scheduled for Phases 3–12).

### 5. Sudeep's Audit Acceptance Gate & Next Assignment
Before moving to **Phase 2 (Product & UX Requirements)**, answer these 4 quick checks in your own words:
1. Which file + endpoint creates a campaign and what status does it start in?
2. Which table holds a payment *before* it is verified, and why do we wait for HMAC verification before crediting `campaigns.current_amount`?
3. What 3 exact numeric features does `detector.predict()` currently use, and why does `donations.py` / `payments.py` convert INR to USD before calling it?
4. When `BLOCKCHAIN_ENABLED=False`, what happens inside `blockchain.store_donation()`?

---

## Session 2 — Phase 2: Product Requirements, Target Architecture & Tech Stack Design (2026-12-25)

### 1. What We Learned
- Verified baseline commit on `feature/crowdshield-upgrade` (`b98df79`) with a clean working tree.
- How **Product Requirements Documents (PRDs)** prevent scope creep by defining exact roles (`Public`, `Donor`, `Campaign Owner`, `Admin`), security guardrails, and edge cases before coding starts.
- How clean backend layering (`Router → Pydantic Schema → Service → Repository → ORM Model`) separates HTTP transport from business rules and database SQL.
- Why synchronous HTTP fits checkout verification and auth, while **Redis + Celery** async workers fit slow OCR, embeddings, and graph computation.

### 2. Files Created / Modified (Design Docs Only — No App Code Changed)
- Created `docs/PRD.md` (roles, RBAC rules, 6 user journeys, 9 critical edge cases, planned screens)
- Created `docs/PROJECT_ARCHITECTURE.md` (target CrowdShield AI block diagram, layering, sync vs async design)
- Created `docs/TECH_STACK_EXPLANATION.md` (simple explanations + interview summaries for React/TS/Tailwind, FastAPI/Pydantic, PostgreSQL/pgvector, Redis/Celery, Isolation Forest, NetworkX, OCR, RAG, LangGraph, Sepolia, Docker, CI/CD)
- Updated `docs/LEARNING_ROADMAP.md` and `docs/DAILY_PROGRESS.md`

### 3. Remaining Tasks / Next Step
- Review `docs/PRD.md` and `docs/PROJECT_ARCHITECTURE.md`, answer the Phase 1/2 check questions, and approve starting **Phase 3 (Frontend Foundation & TypeScript Setup)** when ready.

---

## Session 3 — Phase 3: Frontend Foundation (TypeScript, Tailwind CSS, Typed Services & UI States) (2026-12-25)

### 1. What We Learned
- Why incremental TypeScript (`"allowJs": true`, `"checkJs": false`, `"noEmit": true`) lets `.ts`/`.tsx` files enjoy strict type safety while keeping existing `.jsx` pages working without risky rewrites.
- How Tailwind CSS (`preflight: false`) coexists safely alongside existing custom CSS tokens in `frontend/src/styles/index.css`.
- Why separating HTTP calls into `src/services/campaignService.ts` and shared loading/empty/error displays into `src/components/StateView.tsx` keeps React page components clean and easy to test.

### 2. Files Created / Modified
- `frontend/package.json`: Added devDependencies (`typescript`, `@types/react`, `@types/react-dom`, `tailwindcss`, `postcss`, `autoprefixer`) plus `typecheck` and `test` scripts.
- `frontend/tsconfig.json`, `frontend/tailwind.config.js`, `frontend/postcss.config.js`, `frontend/src/api.d.ts`, `frontend/src/styles/index.css`: TypeScript + Tailwind incremental configuration.
- `frontend/src/types/api.ts`: Strict domain types (`Campaign`, `DonationRecord`, `User`, `PaymentMethodId`, `PaymentStatus`, `RiskLevel`, etc.).
- `frontend/src/services/campaignService.ts`: Typed API client functions (`listCampaigns`, `getCampaignDetail`, `createCampaign`, `extractApiError`).
- `frontend/src/components/StateView.tsx`: Reusable accessible `LoadingState`, `EmptyState`, and `ErrorState` components.
- `frontend/src/pages/Campaigns.jsx`: Wired to `campaignService` + `StateView` with retry support.
- `frontend/tests/requirements.test.mjs`: Added `.ts`/`.tsx` transform hook, `<select>` options shim in `DomElement`, and `Campaigns` loading/error+retry/empty/populated tests.

### 3. Commands & Test Checks
- `npm run typecheck` (`tsc --noEmit`) → 0 errors.
- `npm test` → all 16 frontend tests passing (after adding `<select>` options shim).
- `npm run build` → Vite + Tailwind production build succeeded.

### 4. Next Step & Practical Exercise
- Inspect `frontend/src/services/campaignService.ts` and add a typed `listMyCampaigns()` helper (or migrate `CreateCampaign.jsx` to `CreateCampaign.tsx`) as hands-on practice, then approve **Phase 4: Backend Architecture & FastAPI Fundamentals**!

---

## Session 4 — Phase 4: Backend Architecture & FastAPI Fundamentals (2026-12-25)

### 1. What We Learned
- How **FastAPI** complements Flask cleanly during incremental migration (`Flask :5000` remains intact while FastAPI `/api/v2` runs independently on `:8000`).
- How clean 4-layer architecture (**Router -> Pydantic Schema -> Service -> Repository**) isolates HTTP parsing, runtime validation, business rules, and SQL queries.
- How **`Depends()` (Dependency Injection)** lets routers request `CurrentActor`, `FastAPISettings`, and `CampaignService` cleanly—and makes unit testing easy via `app.dependency_overrides`.
- How request-ID logging middleware and global exception handlers prevent leaking stack traces, passwords, tokens, or raw SQL strings.

### 2. Files Created / Modified
- `backend/requirements.txt`: Added `fastapi==0.168.4`, `uvicorn[standard]==0.58.0`, `pydantic==2.14.4`, `httpx==0.29.0`.
- `backend/fastapi_app/__init__.py` & `backend/fastapi_app/main.py`: Parallel FastAPI application factory (`create_fastapi_app()`), CORS allow-list, request-ID middleware, and OpenAPI `/docs`.
- `backend/fastapi_app/core/config.py`: Read-only `FastAPISettings` excluding secret keys, plus `get_signing_secret()`.
- `backend/fastapi_app/core/logging_config.py`: Request timing + `X-Request-ID` middleware (no credentials or raw bodies logged).
- `backend/fastapi_app/core/errors.py`: Typed domain exceptions (`401`, `403`, `404`, `400`, `503`) + sanitized `422` and `500` JSON handlers.
- `backend/fastapi_app/core/dependencies.py`: `HTTPBearer` token verification, `require_authenticated_actor`, `require_complete_profile_actor`, `require_admin_actor`, and service/repo DI factories.
- `backend/fastapi_app/schemas/common.py` & `backend/fastapi_app/schemas/campaign.py`: Pydantic v2 request/response contracts with INR bounds (`₹100`–`₹1,00,00,000`).
- `backend/fastapi_app/repositories/campaign_repo.py`: Parameterized MySQL query wrapper reusing `backend/db.py` (`query_db`).
- `backend/fastapi_app/services/campaign_service.py`: Business logic for public vs owner/admin visibility, progress %, and INR amount enrichment (`backend/currency.py`).
- `backend/fastapi_app/routers/health.py` & `backend/fastapi_app/routers/campaigns.py`: `/api/v2/health`, `GET /api/v2/campaigns`, `GET /api/v2/campaigns/{campaign_id}`, `POST /api/v2/campaigns`.
- `backend/tests/test_fastapi_phase4.py`: FastAPI `TestClient` tests for health, OpenAPI `/docs`, INR conversions, visibility rules, `401`/`403`/`422`/`503`, and parameterized SQL filters.
- `docs/FILE_STRUCTURE_GUIDE.md` & `docs/LEARNING_ROADMAP.md`: Updated documentation tracking the parallel FastAPI package layout.

### 3. Commands & Test Checks
- `backend\myenv\Scripts\python.exe -m pip install fastapi 'uvicorn[standard]' pydantic httpx` -> installed inside `backend\myenv`.
- `backend\myenv\Scripts\python.exe -m unittest discover -s backend\tests -v` -> verified Flask + FastAPI tests side-by-side.
- `frontend`: `npm run typecheck` and `npm test` -> verified zero regressions.

### 4. Remaining Issues & Next Practical Assignment
- **Remaining:** `fastapi_app` currently bridges MySQL via `backend/db.py`; Phase 5 introduces **PostgreSQL + SQLAlchemy ORM + Alembic migrations + `pgvector` schema** before full JWT auth in Phase 6.
- **Hands-On Exercise:** In `backend/fastapi_app/routers/campaigns.py` + `services/campaign_service.py` + `repositories/campaign_repo.py`, add `GET /api/v2/campaigns/mine` protected by `require_authenticated_actor` and test it in `backend/tests/test_fastapi_phase4.py`.

---

## Session 5 — Phase 5: Database Design, SQLAlchemy ORM & Alembic Migrations (2026-12-25)

### 1. What We Learned
- Core relational database design concepts: Primary Keys, Foreign Keys (`CASCADE` vs `SET NULL`), Joins, Indexes, named `CHECK` constraints, exact `NUMERIC(12,2)` currency storage, and `SELECT ... FOR UPDATE` ACID transaction rollbacks.
- Key differences between **MySQL (`crowdfunding_db`)** and **PostgreSQL 18**: `AUTO_INCREMENT` -> `IDENTITY`, `TINYINT(1)` -> native `BOOLEAN`, `ENUM` -> `VARCHAR + CHECK`, `JSONB`, `TIMESTAMPTZ`, and `pgvector` embeddings (`VECTOR(384)`).
- Why **Alembic** version-controlled migrations (`upgrade` / `downgrade`) eliminate manual `ALTER TABLE` schema drift and provide an instant rollback path.

### 2. Files Created / Modified
- `backend/requirements.txt`, `backend/config.py`, `backend/.env.example`: Added `SQLAlchemy==2.1.10`, `alembic==1.20.1`, `psycopg[binary]==3.3.11`, `pgvector==0.5.1`, and `DATABASE_URL` / `VECTOR_EMBEDDING_DIM` placeholder config.
- `docs/DATABASE_DESIGN.md`: Complete 17-table relational + AI schema mapping, MySQL vs PostgreSQL comparison, concurrency rules, synthetic test-data rules, and rollback plan.
- `backend/fastapi_app/db/base.py`, `session.py`, `models.py`, `__init__.py`: `DeclarativeBase` with naming conventions, `get_db()` transactional session lifecycle, and 17 ORM models (10 migrated + `documents`, `document_findings`, `document_chunks`, `risk_assessments`, `investigations`, `audit_logs`, `blockchain_records`).
- `backend/alembic.ini`, `backend/migrations/env.py`, `script.py.mako`, `versions/0001_initial_crowdshield_schema.py`: Versioned initial PostgreSQL schema + downgrade rollback.
- `backend/tests/test_database_phase5.py`: Tests verifying 17-table metadata, PostgreSQL dialect DDL (`VECTOR(384)`/`JSONB`/`NUMERIC`), joins, FK/CHECK constraints, transaction rollback, Alembic upgrade/downgrade roundtrip, and offline PostgreSQL DDL output.
- Updated `docs/LEARNING_ROADMAP.md`, `docs/DAILY_PROGRESS.md`, and `docs/FILE_STRUCTURE_GUIDE.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** Live `crowdfunding_db` MySQL data stays untouched until FastAPI auth/routes reach parity (Phases 6–7); local `PostgreSQL 18` does not yet have `pgvector`'s `vector.control` binary installed (`docker` `pgvector/pgvector:pg18` or Windows binary setup can enable it before RAG Phase 11).
- **Hands-On Exercise:** Run `backend\myenv\Scripts\alembic.exe -c backend\alembic.ini -x dummy=1 upgrade head --sql` (or inspect `0001_initial_crowdshield_schema.py`) and explain why `donations` uses `Numeric(12, 2)` instead of `Float` and why `document_chunks` has an index on `campaign_id`.

---

## Session 6 — Phase 6: Authentication, JWT Tokens, RBAC & Biometric Integration (2026-12-25)

### 1. What We Learned
- **Authentication vs Authorization (RBAC):** Authentication proves identity (password + PoW + keystroke rhythm -> signed `HS256` JWT), while Authorization checks role/state permissions (`require_live_user`, `require_complete_profile_actor`, `require_live_admin`).
- **JWT Structure & Revocation (`token_version`):** Stateless JWT claims (`sub`, `username`, `is_admin`, `ver`, `exp`) plus checking `user.token_version` in `require_live_user` lets password resets and lockouts revoke old tokens instantly.
- **Biometric Security Boundaries:** Passwords (`scrypt` via Werkzeug) always verify first; minor typos and uncertain matches safely trigger retry/fallback (`202`), while suspicious typing or 3 wrong passwords enforce a 6-hour lockout (`login_blocks`) without extending active locks or logging raw keys/passwords.

### 2. Files Created / Modified
- `backend/requirements.txt`, `backend/config.py`, `backend/.env.example`, `backend/fastapi_app/core/config.py`: Pinned `PyJWT==2.15.1` and added `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES`.
- `backend/alembic.ini`, `backend/fastapi_app/db/models.py`, `backend/migrations/versions/0002_add_user_token_version.py`: Added `users.token_version` (`>= 1`) with reversible upgrade/downgrade and fixed `path_separator = os`.
- `backend/fastapi_app/core/security.py`, `errors.py`, `dependencies.py`: Password hashing, `create_access_token` / `decode_access_token`, `BlockedAccountError`/`ConflictError`, `require_live_user`, and `require_live_admin`.
- `backend/fastapi_app/schemas/auth.py`, `repositories/auth_repo.py`, `services/auth_service.py`, `routers/auth.py`, `main.py`: Mounted `/api/v2/auth/*` (`config`, `register`, `login`, `me`, `profile`, `password`, `admin/users/{id}/unblock`).
- `backend/tests/test_auth_phase6.py`: End-to-end Alembic + SQLAlchemy + FastAPI `TestClient` tests for registration, JWT lifecycle, 3-attempt countdown, 6h lockouts & expiry, typos/uncertain fallback, password-change JWT revocation, and RBAC abuse.
- Updated `docs/LEARNING_ROADMAP.md`, `docs/DAILY_PROGRESS.md`, `docs/FILE_STRUCTURE_GUIDE.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** Legacy Flask session cookie `/api/auth/*` (`:5000`) stays active side-by-side until Phase 7 completes campaign, donation, and INR payment APIs on FastAPI v2 (`/api/v2/*`).
- **Hands-On Exercise:** Add an admin-only `GET /api/v2/auth/admin/blocks` endpoint listing active unexpired `LoginBlock` rows using `Depends(require_live_admin)` in `backend/fastapi_app/routers/auth.py` and test `401` (anon), `403` (donor), and `200` (admin) in `backend/tests/test_auth_phase6.py`.

---

## Session 7 — Phase 7: Campaign CRUD, INR Payments, Idempotency & Webhooks (2026-12-25)

### 1. What We Learned
- **Server-Side Financial Authority:** Prices/paise (`amount * 100`), currencies (`INR`), and campaign eligibility must be computed strictly server-side; raw card/CVV/UPI PIN fields must fail fast (`400`) before business logic or storage.
- **Database Concurrency & Idempotency (`SELECT ... FOR UPDATE`):** Locking both `PaymentTransaction` and `Campaign` rows prevents concurrent final donations from over-funding a campaign and lets repeated verify callbacks / webhooks return `200 already_verified` safely without double-crediting.
- **Verified Webhooks & Cross-Currency Preservation:** `X-Razorpay-Signature` / `X-Payment-Signature` HMAC checks + `provider_event_id` deduplication prevent spoofed captures/disputes, while `INR <-> USD` conversion keeps legacy `'USD'` campaigns accurate during donations and refunds.

### 2. Files Created / Modified
- `backend/fastapi_app/core/errors.py`, `gateway_adapter.py`, `dependencies.py`: Added `GatewayError`, `PaymentGatewayAdapter` (Razorpay HTTP vs. SQLAlchemy `SandboxPayment`), and `reject_sensitive_payment_body` guard.
- `backend/fastapi_app/schemas/campaign.py`, `payment.py`, `donation.py`: Validation & response DTOs for campaign CRUD/review, INR checkout lifecycle, webhooks, refunds, and donor ledgers.
- `backend/fastapi_app/repositories/campaign_orm_repo.py`, `payment_repo.py`: SQLAlchemy `.with_for_update()` locking, non-PII behavioral signal aggregation, `RiskAssessment`, `FraudRiskEvent`, and `AuditLog` helpers.
- `backend/fastapi_app/services/campaign_service.py`, `payment_service.py`: Campaign owner/admin lifecycle, INR order/verify/sync/cancel/failure, ML+risk evaluation, refunds, and webhooks.
- `backend/fastapi_app/routers/campaigns.py`, `payments.py`, `donations.py`, `main.py`: Mounted complete campaign CRUD, admin review, INR payment, webhook, refund, and donation endpoints under `/api/v2`.
- `backend/tests/test_payments_phase7.py`: Integration suite against Alembic-migrated DB covering INR config, CRUD/RBAC, 503 missing keys, raw card rejection, sandbox verify & idempotency, concurrent goal protection, USD preservation, webhooks & refunds.
- `docs/API_DOCUMENTATION.md`, `LEARNING_ROADMAP.md`, `DAILY_PROGRESS.md`, `FILE_STRUCTURE_GUIDE.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** `React` frontend (`frontend/src/api.js`) still points to Flask (`:5000`) until AI/ML & Investigation APIs are also integrated cleanly; local `ml_model.py` uses our v1 Isolation Forest baseline ready for Phase 8 v2 evaluation + NetworkX graph modeling.
- **Hands-On Exercise:** In `backend/fastapi_app/routers/campaigns.py` + `campaign_service.py` + `campaign_orm_repo.py`, add `POST /api/v2/admin/campaigns/{campaign_id}/toggle-active` (`Depends(require_live_admin)`) to pause/resume a live campaign cleanly and write a test verifying `403` (non-admin) and `200` (admin).

---

## Session 8 — Phase 8: ML Anomaly Detection v2 & NetworkX Graph Analysis (2026-12-25)

### 1. What We Learned
- **Preventing Data Leakage & False Precision:** Always split train/test (`75% / 25%` stratified) *before* fitting `StandardScaler`; measure Precision, Recall, F1, PR-AUC, and False Positive Rate on held-out samples with overlapping borderline behavior rather than judging accuracy alone.
- **Uncalibrated Signals vs. Human Decisions:** `IsolationForest` scores (`is_calibrated=False`) and `NetworkX` donor-campaign clusters are investigative leads—not fraud proof—requiring human review and immutable `AuditLog` records.
- **Zero-PII Behavioral Feature Design:** Excluding personal identity fields prevents biased scoring while log-scaling rupee values keeps metrics fair across diverse INR gift sizes.

### 2. Files Created / Modified
- `backend/requirements.txt`: Pinned `networkx==3.7`.
- `backend/fastapi_app/ml/` (`__init__.py`, `features.py`, `detector_v2.py`, `graph_analyzer.py`, `trainer.py`, `artifacts/ml_model_v2.joblib`): 6-feature Pydantic-validated preprocessing, leakage-free `iforest-v2-inr-6f` trainer/scorer (measured synthetic holdout: `Precision=0.973`, `Recall=0.9474`, `F1=0.96`, `PR-AUC=0.9972`, `FPR=0.0033`), and NetworkX bipartite analyzer (`SELF_DONATION_PATTERN`, `HIGH_DONOR_CONCENTRATION`, `SHARED_DONOR_CLUSTER`).
- `backend/fastapi_app/schemas/risk.py`, `services/risk_service.py`, `routers/risk.py`, `core/dependencies.py`, `main.py`: Mounted admin-only `/api/v2/admin/ml/status`, `/api/v2/admin/ml/score`, `/api/v2/admin/campaigns/{id}/graph-risk`, and `/api/v2/admin/risk-events/{id}/review`.
- `backend/tests/test_ml_graph_phase8.py`: Automated tests covering PII-free feature validation, holdout evaluation & artifact reload, NetworkX pattern detection, RBAC enforcement, and human false-positive clearing.
- `docs/AI_ML_EXPLANATION.md`, `LEARNING_ROADMAP.md`, `DAILY_PROGRESS.md`, `FILE_STRUCTURE_GUIDE.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** Held-out metrics are evaluated on synthetic INR data (since real labeled production fraud data does not exist yet); document proof upload & OCR extraction come in Phase 9.
- **Hands-On Exercise:** Run `Push-Location backend; .\myenv\Scripts\python.exe -m fastapi_app.ml.trainer; Pop-Location` to inspect the confusion matrix (`tp=36, fp=1, tn=299, fn=2`), and explain in plain English why we report **PR-AUC** alongside **Precision/Recall** instead of just saying "accuracy is 99%."

---

## Session 9 — Phase 9: Document Upload, Private Storage & Async OCR (2026-12-25)

### 1. What We Learned
- **Secure File Upload Validation:** Checking extension/MIME headers alone is unsafe because an attacker can rename `malware.exe` to `invoice.pdf`. Inspecting exact magic headers (`%PDF-`, PNG, JPEG) and decoding structure with `pypdf`/`Pillow` *before* disk writes blocks forged files early.
- **Private Storage vs. Public URLs:** Uploaded campaign evidence belongs inside a non-web-served directory (`PRIVATE_UPLOAD_DIR`) keyed by random UUIDs, served strictly through RBAC-checked download routes with `.is_relative_to()` path-traversal checks.
- **Async Workers & Untrusted OCR Text:** Celery + Redis offload slow OCR (`queued` vs offline `queued_retry`), while extracted text is treated strictly as untrusted data—prompt injection directives never approve campaigns, and low-confidence / unavailable OCR stays `uncertain` for human review.

### 2. Files Created / Modified
- `backend/requirements.txt`, `backend/config.py`, `backend/.env.example`, `.gitignore`: Added `python-multipart`, `pypdf`, `pillow`, `pytesseract`, `celery`, `redis`, safe `PRIVATE_UPLOAD_DIR` / `CELERY_*` settings, and ignored `backend/private_uploads/`.
- `backend/fastapi_app/documents/` (`validator.py`, `storage.py`, `extractor.py`): Magic-byte + structural validators, traversal-safe `PrivateStorage`, `pypdf`/Tesseract extraction, INR claim parser, and injection detector.
- `backend/fastapi_app/workers/` (`celery_app.py`, `ocr_tasks.py`): Celery worker + `OcrTaskDispatcher` supporting eager testing, Redis queuing, and offline `queued_retry` degradation.
- `backend/fastapi_app/schemas/document.py`, `repositories/document_repo.py`, `services/document_service.py`, `routers/documents.py`, `core/dependencies.py`, `main.py`: Mounted private upload/list/download and admin OCR/review routes.
- `backend/tests/test_documents_phase9.py`: Verified empty/oversized/`MZ`-exe/corrupt-PDF/corrupt-PNG rejection, traversal blocking, RBAC owner-vs-donor privacy, eager Celery PDF extraction, prompt-injection defense, offline/blurry OCR uncertainty, and admin review audits.
- Updated `docs/LEARNING_ROADMAP.md`, `docs/DAILY_PROGRESS.md`, and `docs/FILE_STRUCTURE_GUIDE.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** Host OS does not currently have `tesseract.exe` or `redis-server` running locally, so image OCR defaults safely to `uncertain` / manual review and broker dispatches mark `queued_retry` until configured (or Dockerized in Phase 16); LLM summarization & RAG vector indexing come in Phases 10–11.
- **Hands-On Exercise:** Inspect `backend/fastapi_app/documents/extractor.py` and trace what happens if someone uploads a PDF whose goal says `₹1,00,000` while the scanned invoice text says `"Estimate: $500 USD"`—does `parse_structured_fields` convert USD to INR before checking the 25% variance?

---

## Session 10 — Phase 10: Bounded LLM Integration, Structured Outputs & Embeddings (2026-12-25)

### 1. What We Learned
- **Tokens, Context Windows & Temperature:** ~1 token ≈ 4 English characters; clamping `max_input_tokens` before calling the API prevents overflow errors, and clamping `temperature <= 0.3` keeps factual evidence summaries grounded.
- **Prompt Injection Defense (`<untrusted_evidence>`):** Owner descriptions and OCR text are untrusted data. Wrapping them in `<untrusted_evidence>` tags, escaping closing tags, and checking injection patterns ensures malicious documents cannot hijack system prompts.
- **Structured Outputs, Tool Schemas & Honest Failure Handling:** Stripping fences and validating LLM responses against Pydantic (`CampaignBriefingOutput`, `human_review_required=True`) prevents malformed JSON crashes; missing `LLM_API_KEY` returns `503 llm_not_configured` honestly instead of inventing answers.

### 2. Files Created / Modified
- `backend/config.py`, `backend/.env.example`, `backend/fastapi_app/core/errors.py`: Added `LLM_*` settings (placeholders only) plus `LLMUnavailableError` (`503`/`504`) and `LLMResponseError` (`502`).
- `backend/fastapi_app/llm/prompts.py` & `client.py`: Token estimation/truncation, delimiter escaping, read-only tool schemas (`get_campaign_summary`, `list_document_findings`), and provider-agnostic `BoundedLLMClient` (OpenAI / Ollama / Gemini + embeddings over `httpx`).
- `backend/fastapi_app/schemas/llm.py`, `services/llm_service.py`, `routers/llm.py`, `core/dependencies.py`, `main.py`: Mounted admin-only `/api/v2/admin/llm/status`, `/briefing`, and `/embed-preview`.
- `backend/tests/test_llm_phase10.py`: Verified RBAC, `503` unconfigured honesty, token clamping, delimiter escaping, Pydantic fence parsing, Gemini `x-goog-api-key` header security, `httpx.TimeoutException` (`504`), and `384`-dim embeddings.
- Updated `docs/LEARNING_ROADMAP.md`, `docs/DAILY_PROGRESS.md`, `docs/FILE_STRUCTURE_GUIDE.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** Calling live chat/embeddings requires configuring a real key (or local Ollama URL) in `backend/.env`; Phase 11 will connect `embed_texts()` into `document_chunks` (`pgvector`) for citation-backed RAG retrieval.
- **Hands-On Exercise:** Inspect `backend/fastapi_app/llm/prompts.py` (`build_readonly_tool_schemas`) and draft a 3rd read-only tool JSON schema (`get_donation_risk_summary`) taking `campaign_id`—making sure it cannot modify any database table!


---

## Session 11 — Phase 11: RAG Pipeline, `pgvector` Retrieval, Citation Verification & Eval (2026-12-25)

### 1. What We Learned
- **Chunking & Token Boundaries:** Fixed word-count heuristics fail on long tokens (e.g., invoice IDs); greedy token-budget chunking (`estimate_tokens(candidate) <= max_tokens`) with backward word overlap keeps chunks safely inside model limits while preserving context across split boundaries.
- **pgvector & Campaign Isolation:** Casting `document_chunks.embedding` to `VECTOR(384)` exposes PostgreSQL `<=>` (`cosine_distance`) cleanly on Postgres while keeping SQLite JSON test compatibility—and enforcing `DocumentChunk.campaign_id == campaign_id` in SQL ensures zero cross-campaign data leakage.
- **Groundedness, Abstention & Citation Checking:** Honest RAG systems return `has_sufficient_evidence = False` without calling the LLM when similarity is below threshold, strip fabricated/hallucinated `cited_chunk_ids` (`citation_mismatch_detected = True`, `grounded = False`), and enforce prompt-injection flags server-side.

### 2. Files Created / Modified
- `backend/fastapi_app/rag/` (`__init__.py`, `chunker.py`, `embedder.py`, `evaluator.py`): Token-bounded overlapping chunker, `local-hash-384` / API embedder, cosine similarity, and Hit@K / MRR synthetic evaluator.
- `backend/fastapi_app/schemas/rag.py`, `repositories/rag_repo.py`, `services/rag_service.py`, `routers/rag.py`: Added campaign-isolated chunk indexing, pgvector/SQLite similarity search, grounded synthesis with citation verification, and mounted `/api/v2/admin/rag/*` via `dependencies.py` + `main.py`.
- `backend/tests/test_rag_phase11.py`: Automated verification of chunk bounds & overlap, `pgvector` PostgreSQL SQL compilation, cross-campaign isolation, `only_confirmed_docs` filtering, irrelevant-query abstention, `503` unconfigured protection, fake citation stripping, conflicting/injected documents, and Hit@K / MRR eval.
- `docs/RAG_EXPLANATION.md`, `LEARNING_ROADMAP.md`, `FILE_STRUCTURE_GUIDE.md`, `DAILY_PROGRESS.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** `local-hash-384` runs offline for lexical/character-trigram similarity while production semantic embeddings require setting `LLM_API_KEY` + running on PostgreSQL with the `pgvector` extension (`VECTOR(384)`). Phase 12 will wire RAG retrieval, ML scoring, NetworkX graph signals, and OCR findings into a stateful read-only LangGraph Investigation Agent.
- **Hands-On Exercise:** Inspect `backend/fastapi_app/rag/evaluator.py` and add a 5th synthetic `RetrievalEvalCase` containing an invoice with conflicting currency symbols (`$500 USD` vs `₹42,500`), then check how `GET /api/v2/admin/rag/eval` reports `hit_at_k` and `mrr`.


---

## Session 12 — Phase 12: LangGraph Investigation Agent (State, Read-Only Tools, Routing & HITL) (2026-12-26)

### 1. What We Learned
- **Agent vs. Chatbot (`StateGraph`):** An investigation agent coordinates multiple read-only evidence steps through deterministic nodes, shared `InvestigationState`, `MemorySaver` `thread_id` checkpoints, and conditional branching (`missing_or_uncertain_evidence`, `elevated_risk_signals`, `standard_evidence_review`).
- **Least-Privilege Read-Only Tools:** Only `ALLOWED_READONLY_TOOLS` (`get_campaign_overview`, `get_donation_activity`, `get_ml_and_graph_summary`, `get_document_and_rag_evidence`) can execute; any unapproved/mutating tool call raises `ForbiddenError("tool_not_allowed")`.
- **Human-in-the-Loop Enforcement:** Every workflow ends in `status="draft_ready"` and `human_decision="pending"`. Only an authenticated human administrator calling `POST /api/v2/admin/investigations/{id}/decision` can record `approved`, `rejected`, or `needs_info` with immutable `AuditLog` entries.

### 2. Files Created / Modified
- `backend/requirements.txt`: Installed & pinned `langgraph==1.3.6` (with `langchain-core`, `langgraph-checkpoint`, `httpx2` dependencies in `backend/myenv/`).
- `backend/fastapi_app/agents/` (`__init__.py`, `tools.py`, `investigation_graph.py`): Strict read-only tool registry + LangGraph `StateGraph` + `MemorySaver` conditional workflow with deterministic synthesis and optional bounded LLM wording polish.
- `backend/fastapi_app/schemas/investigation.py`, `repositories/investigation_repo.py`, `services/investigation_service.py`, `routers/investigations.py`, `core/dependencies.py`, `main.py`: Mounted `/api/v2/admin/investigations/*`.
- `backend/tests/test_agent_phase12.py`: Verified tool allow-list enforcement, PII omission, all 3 conditional graph routing branches, RAG evidence collection, prompt-injection immunity, optional `503`/mocked LLM synthesis, RBAC checks, and human decision persistence.
- `docs/LANGGRAPH_AGENT_GUIDE.md`, `LEARNING_ROADMAP.md`, `FILE_STRUCTURE_GUIDE.md`, `DAILY_PROGRESS.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** `MemorySaver` holds ephemeral LangGraph checkpoints per run while durable case findings live in the `investigations` database table; Phase 13 will upgrade Sepolia blockchain verification and store audit trails inside `blockchain_records`.
- **Hands-On Exercise:** Inspect `route_by_evidence_and_risk()` in `backend/fastapi_app/agents/investigation_graph.py` and trace why `triage_missing_or_uncertain_docs` is checked *before* `triage_elevated_risk`—what would happen if a campaign had zero uploaded documents AND high donation risk?


---

## Session 13 — Phase 13: Ethereum Sepolia Read-Only Verification & Audit Trail (2026-12-26)

### 1. What We Learned
- **On-Chain Inclusion vs. Real-World Proof:** Verifying a Sepolia transaction proves immutable event inclusion (`DonationStored`) from submission time onward, *not* off-chain authenticity of medical bills or campaign claims.
- **Read-Only RPC Security:** Reading receipts (`eth_getTransactionReceipt`) and decoding ABI event logs (`process_receipt`) requires **no `WALLET_PRIVATE_KEY`** and never exposes private keys or `ETHEREUM_RPC_URL` in public status routes.
- **ABI & Subunit Alignment:** `DonationStorage.sol` scales monetary `amount` by `× 100` (paise subunits for INR) and emits `DonationStored`; comparing decoded `transactionId`, `amount_subunits`, contract address, and `chain_id == 11155111` transitions `blockchain_records` cleanly across `pending`, `verified`, `mismatch`, and `failed`.

### 2. Files Created / Modified
- `backend/requirements.txt`: Installed prebuilt wheels and updated pins to `web3==8.0.0`, `eth-account==0.14.0` in `backend/myenv/`.
- `backend/fastapi_app/blockchain/` (`__init__.py`, `verifier.py`), `schemas/blockchain.py`, `repositories/blockchain_repo.py`, `services/blockchain_service.py`, `routers/blockchain.py`, `core/dependencies.py`, `main.py`: Mounted `/api/v2/blockchain/status`, `/api/v2/campaigns/{id}/blockchain`, `/api/v2/admin/blockchain/records`, and `/api/v2/admin/blockchain/verify`.
- `backend/tests/test_blockchain_phase13.py`: Verified secret non-exposure, genuine `eth_abi`/`Web3.keccak` binary `DonationStored` decoding, amount/chain/contract mismatches, reverts (`status=0`), `TransactionNotFound` pending preservation, `503` unconfigured RPC, campaign visibility RBAC & `AuditLog` persistence.
- `docs/BLOCKCHAIN_GUIDE.md`, `LEARNING_ROADMAP.md`, `FILE_STRUCTURE_GUIDE.md`, `DAILY_PROGRESS.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** Live on-chain RPC testing against Sepolia requires configuring a real `ETHEREUM_RPC_URL` and deployed `CONTRACT_ADDRESS` in `backend/.env` (kept unset/placeholder in repo). Next, Phase 14 will build the **Admin Investigation & CrowdShield AI UI Workspace** in React + TypeScript!
- **Hands-On Exercise:** Compare `backend/contracts/DonationStorage.sol` lines 53–58 (`event SuspiciousDonationAlert`) with `backend/config.py` (`CONTRACT_ABI`), and write out the exact JSON ABI dict needed if we also want `SepoliaVerifier` to decode `SuspiciousDonationAlert` logs!


---

## Session 14 — Phase 14: React + TypeScript Admin Investigation UI & Dashboards (2026-12-26)

### 1. What We Learned
- **Connecting Multiple APIs Cleanly (`v2Api.ts` vs `api.js`):** Keeping `api.js` (Flask `:5000` cookie session) untouched while introducing `v2Api.ts` (`VITE_V2_API_BASE || 'http://localhost:8000'` Bearer JWT) prevents breaking any working legacy pages while giving the AI Investigation Workspace full access to FastAPI v2.
- **Type Safety Across `.ts`/`.tsx` & Existing `.jsx` Components:** Adding concise declaration files (`Alert.d.ts`, `currency.d.ts`, `useKeystroke.d.ts`) lets strict TypeScript (`"strict": true`) type-check React + TypeScript components smoothly (and caught `StateView.tsx` prop names during build-time typechecking before runtime!).
- **Honest AI & Human Decision UX:** Displaying uncalibrated ML disclaimers, OCR mismatch notes, prompt-injection badges, LangGraph `step_trace` + `open_questions`, and Sepolia limitation notices side-by-side keeps final judgment explicitly in human hands.

### 2. Files Created / Modified
- `frontend/src/types/v2.ts`, `services/v2Api.ts`, `services/v2AdminService.ts`: Typed FastAPI v2 DTOs and PoW + Bearer JWT admin service functions.
- `frontend/src/components/InvestigationWorkbench.tsx`, `pages/AdminInvestigations.tsx`, `Alert.d.ts`, `utils/currency.d.ts`, `hooks/useKeystroke.d.ts`: Full TypeScript investigation workbench displaying ML/Graph leads, Documents/OCR review, RAG indexing/citations, LangGraph drafts + human decision actions, and Sepolia receipt verification.
- `frontend/src/pages/AdminPanel.jsx`, `frontend/src/App.jsx`, `frontend/src/components/Navbar.jsx`: Added `'AI Investigation'` tab + protected `/admin/investigations` route (`AdminRoute`).
- `frontend/tests/requirements.test.mjs`: Added 2 interactive Phase 14 tests verifying v2 PoW login, RAG citation injection flags, LangGraph execution + `Human: Approve Case`, Sepolia verification, `ErrorState` Retry recovery & disconnect.
- Updated `docs/LEARNING_ROADMAP.md`, `FILE_STRUCTURE_GUIDE.md`, `DAILY_PROGRESS.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** End-to-end security hardening & abuse testing across Flask + FastAPI + React comes in Phase 15 (`TEST` hardening), followed by Docker Compose + CI/CD in Phases 16–17.
- **Hands-On Exercise:** Open `frontend/src/components/InvestigationWorkbench.tsx` and trace what happens if an unconfigured FastAPI server returns HTTP `503 llm_not_configured` when an admin clicks **"Ask Grounded RAG (LLM)"** vs **"Search Chunks (Offline)"**. How does `runAction` + `extractV2Error` surface that error cleanly without crashing the dashboard?


---

## Session 15 — Phase 15: Testing & Security Hardening (2026-12-26)

### 1. What We Learned
- **Defense-in-Depth Headers & Proxy Cache Control:** Attaching `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, and `Cache-Control: no-store` on `/api/v2/auth/*` and `/api/v2/admin/*` protects browsers and proxies from MIME sniffing, clickjacking, and sensitive JSON caching.
- **Bounded Upload Memory Reads:** Reading `await file.read(MAX_UPLOAD_BYTES + 1)` cleanly before parsing rejects huge uploads with `413 file_too_large` without buffering megabytes of junk data into server RAM.
- **Abuse-Driven Security Verification:** Security testing must exercise negative/attacker paths systematically (`401` anonymous, `403` non-admin donor across 21 admin endpoints, `https://evil.example` CORS preflight rejection, path traversal `../..`, secret scrubbing in request logs, and frontend `<AdminRoute>` redirects).

### 2. Files Created / Modified
- `.gitignore`: Added `backend/myenv/`, `*.db`, `*.sqlite3`, and `.pytest_cache/` so virtual environments and test artifacts never get tracked in Git.
- `backend/fastapi_app/core/logging_config.py`: Added defensive HTTP security response headers (`nosniff`, `DENY`, `no-referrer`, `Permissions-Policy`, and `no-store` for auth/admin routes).
- `backend/fastapi_app/routers/documents.py`: Enforced bounded upload reads (`MAX_UPLOAD_BYTES + 1`) and sanitized download `Content-Disposition` filenames.
- `backend/tests/test_security_phase15.py`: Added 5 security tests covering headers, secret-free logs/public configs, bounded uploads & traversal checks, 21-route admin RBAC abuse matrix, and CORS preflight blocking.
- `frontend/tests/requirements.test.mjs`: Added `AdminRoute` UI redirect security test for anonymous and non-admin callers.
- Updated `docs/LEARNING_ROADMAP.md`, `FILE_STRUCTURE_GUIDE.md`, and `DAILY_PROGRESS.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** Containerization (Dockerfiles & `docker-compose.yml` for PostgreSQL/pgvector, Redis, Celery, FastAPI, Flask, Frontend) comes next in **Phase 16**, followed by GitHub Actions CI & deployment runbooks in **Phase 17**.
- **Hands-On Exercise:** Open `backend/fastapi_app/core/logging_config.py` and `backend/tests/test_security_phase15.py`, and explain in your own words why we test **both** `401 Unauthorized` (missing JWT) AND `403 Forbidden` (authenticated non-admin donor JWT) on every `/api/v2/admin/*` route rather than checking just one!


---

## Session 16 — Phase 16: Docker & Docker Compose Orchestration (2026-12-26)

### 1. What We Learned
- **Multi-Stage Frontend Builds (`node:20-alpine` -> `nginx:1.27-alpine`):** Building TypeScript/Vite inside an ephemeral build image and copying only `/app/dist` into Nginx keeps the final frontend image small and excludes devDependencies and test files, while `try_files $uri $uri/ /index.html;` handles client-side React Router paths cleanly.
- **Container Binding (`0.0.0.0` vs `127.0.0.1`):** Reading `backend/app.py` revealed Flask defaulted to `localhost:5000`; inside Docker Compose, `flask --app app:app run --host 0.0.0.0 --port 5000` is required so Nginx/host requests can reach the Flask container cleanly.
- **Shared Private Volumes (`private_uploads_data`) & Ordering (`depends_on`):** Sharing one isolated volume between `fastapi` and `celery_worker` lets background OCR read privately stored uploads safely while `migrate` (`alembic upgrade head`) finishes before web workers boot.

### 2. Files Created / Modified
- `backend/Dockerfile`, `backend/.dockerignore`: Non-root `appuser` Python 3.12 runtime with `tesseract-ocr` + `libpq5`, blocking `.env`/`myenv/`/`private_uploads/` from build contexts.
- `frontend/Dockerfile`, `frontend/.dockerignore`, `frontend/nginx.conf`: Multi-stage Node 20 -> Nginx 1.27 SPA server with security headers (`nosniff`, `DENY`, `no-referrer`).
- `docker-compose.yml`, `.env.docker.example`, `.gitignore`: Orchestrates `postgres` (`pgvector/pgvector:pg16`), `redis`, `migrate`, `fastapi`, `celery_worker`, `mysql` (`backend/schema.sql`), `flask`, and `frontend` with healthchecks and placeholder secrets only.
- `backend/tests/test_docker_phase16.py`: Verifies Compose YAML wiring, module entrypoints, non-root `USER`, `.dockerignore` coverage, Nginx headers, and placeholder env hygiene.
- Updated `docs/LEARNING_ROADMAP.md`, `FILE_STRUCTURE_GUIDE.md`, and `DAILY_PROGRESS.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** Docker CLI / Docker Desktop is not currently installed on this Windows host, so container images were verified via static YAML/Dockerfile/entrypoint inspection and automated tests rather than `docker compose up --build`. Phase 17 will add GitHub Actions CI + `DEPLOYMENT_GUIDE.md` so Linux CI runners build Docker images automatically!
- **Hands-On Exercise:** Open `docker-compose.yml` and trace what happens cleanly on boot between `postgres`, `migrate`, `fastapi`, and `celery_worker`—why is `restart: "no"` + `condition: service_completed_successfully` used on `migrate`?


---

## Session 17 — Phase 17: CI/CD, Deep Readiness Probes, Logging & Deployment Runbook (2026-12-26)

### 1. What We Learned
- **Liveness vs. Readiness (`GET /api/v2/health` vs. `GET /api/v2/health/ready`):** Liveness answers "is the Python process alive?", while Readiness checks real database connectivity (`SELECT 1`), ML artifact availability, private upload storage writability, and non-sensitive integration states (`llm`, `redis_broker`, `sepolia_rpc`), returning `503 not_ready` safely without leaking DB URLs or passwords.
- **Structured JSON Production Logs (`LOG_FORMAT=json`):** Cloud log collectors parse single-line JSON cleanly while local development keeps readable text logs—always scrubbing secrets and tokens.
- **Gated CI Pipelines (`.github/workflows/ci.yml`):** Running locked installs, syntax checks (`compileall`), backend tests, Alembic Postgres SQL generation, TypeScript typecheck, frontend tests, and Vite production build *before* building Docker images catches broken PRs early.

### 2. Files Created / Modified
- `backend/fastapi_app/schemas/common.py` & `routers/health.py`: Added `ReadinessResponse` and `GET /api/v2/health/ready` (`200 ready` / `503 not_ready`).
- `backend/fastapi_app/core/logging_config.py`: Added `JsonLogFormatter` enabled cleanly via `LOG_FORMAT=json`.
- `.github/workflows/ci.yml`: Added 3-job gated CI workflow (`backend-ci`, `frontend-ci`, `docker-build-smoke`).
- `docs/DEPLOYMENT_GUIDE.md`: Production deployment checklist, migration sequence, smoke tests, structured logging, rollback runbook (`alembic downgrade -1`), and troubleshooting table.
- `backend/tests/test_ci_ops_phase17.py`: Verified readiness `200`/`503` without secret leakage, JSON log formatting, and all required `.github/workflows/ci.yml` CI gates.
- Updated `docs/LEARNING_ROADMAP.md`, `FILE_STRUCTURE_GUIDE.md`, and `DAILY_PROGRESS.md`.

### 3. Remaining Issues & Next Practical Assignment
- **Remaining:** Only **Phase 18 (Portfolio Documentation, Architecture Storytelling & Mock Technical Interview)** remains on the roadmap!
- **Hands-On Exercise:** Open `docs/DEPLOYMENT_GUIDE.md` and `.github/workflows/ci.yml`, and explain why `docker-build-smoke` sets `needs: [backend-ci, frontend-ci]` instead of building containers in parallel before tests pass.


---

## Session 18 — Phase 18 (Roadmap Complete): Portfolio Storytelling, Demo Script & Interview Mastery (2026-12-26)

### 1. What We Completed
- **Portfolio Storytelling (`README.md`):** Upgraded the repository README with system architecture, stack justifications, dual local/Docker setup, ML/RAG metrics, honest scope caveats, and documentation links.
- **Technical Demo & Mock Interview (`docs/INTERVIEW_AND_DEMO_GUIDE.md`):** Authored a step-by-step 6-minute synthetic demo script, 10 project-grounded interview answers, and an honest Handbook §14 final acceptance audit separating locally tested modules from live external infrastructure requirements.
- **Full Roadmap Closure (Phases 1–18):** Completed all 18 phases cleanly while preserving existing Flask + MySQL + React behavior throughout.

### 2. Files Created / Modified
- `README.md`
- `docs/INTERVIEW_AND_DEMO_GUIDE.md`
- `docs/LEARNING_ROADMAP.md`
- `docs/FILE_STRUCTURE_GUIDE.md`
- `docs/DAILY_PROGRESS.md`

### 3. Final Verification Practice
Walk aloud through the 6-minute synthetic demo in `docs/INTERVIEW_AND_DEMO_GUIDE.md` once cleanly, then customize real environment secrets inside `.env` / `.env.docker` before pushing to GitHub Actions!


---

## Session 19 — CrowdShield AI 2.0: Premium Fintech UI/UX Redesign (Phases 1–14 Complete) (2026-12-26)

### 1. What We Learned & Built Across CrowdShield AI 2.0
- **Phase 1 (Repository Audit & Local Fix):** Diagnosed the local SQLite v2 login error (`sudeep123@gmail.com` missing from seeded `crowdshield_local.db` rows), audited all Flask (`/api/*`) + FastAPI v2 (`/api/v2/*`) capabilities, and planned the dark-navy fintech transformation without breaking existing endpoints.
- **Phase 2 (Design System & Component Kit):** Defined dark-navy & charcoal tokens (`--canvas: #060913`, `--surface: #0D1322`, Electric Violet `#7C3AED`, Cyan `#06B6D4`, `Manrope`/`Inter`/`JetBrains Mono`) in `frontend/index.html`, `tailwind.config.js`, and `src/styles/index.css`; created modular reusable TSX components (`GlassCard`, `StatMetricCard`, `HashChip`, `RiskGauge`, `TrendChart`, `ToastProvider`, `ConfirmModal`, `SkeletonCard`/`SkeletonTable`, `PaginationBar`, `DashboardSidebar`) plus dark-glass `StateView` and `SandboxCheckoutModal`.
- **Phase 3 (Landing Page & Brand Shell):** Upgraded `Navbar`, `Footer`, `CampaignCard`, and `Home` with honest live API telemetry (`Promise.allSettled`), illustrative interactive verification walkthrough, 4-experience grid, 8-checkpoint selector, skeleton loading, and `ErrorState` Retry recovery.
- **Phase 4 (Auth & Onboarding):** Brought consistent accessible `<PasswordField>` eye toggles to both `Register.jsx` and `Login.jsx`, added privacy-preserving enrollment/capture readiness badges, and preserved 3-attempt countdowns, 6h lockouts, PoW, and fallback flows.
- **Phase 5 (User Dashboard):** Upgraded `Dashboard.jsx` onto `DashboardSidebar`, `StatMetricCard`s, `TrendChart`, paginated campaign & donation tables, `ConfirmModal` campaign delete confirmation, printable `DonationReceiptModal`, and `<PasswordField>` toggles inside `PasswordTab`.
- **Phase 6 (Discovery Marketplace):** Added INR KPI summary tiles, clear search (`✕`), one-click `Reset Filters`, skeleton placeholders, and 9-per-page `PaginationBar` to `Campaigns.jsx`.
- **Phase 7 (Campaign Creation Wizard):** Built a 3-step guided wizard (`Story & INR Goal` -> `Transparency Plan` -> `Review & Submit`) in `CreateCampaign.jsx` with INR goal presets, structured description builder, profile gate preservation, and sticky live card preview.
- **Phase 8 (Donor Experience & Checkout):** Upgraded `CampaignDetail.jsx` with skeleton/ErrorState recovery, paginated verification ledger (`HashChip`), post-donation and row-level printable receipts (`DonationReceiptModal`), and untouched INR Sandbox/Razorpay HMAC verification (keeping `1` DOM amount `<input>`).
- **Phase 9 (Admin Intelligence Command):** Modularized `AdminLogsAndChainTabs.jsx` out of `AdminPanel.jsx`, added `RiskGauge` screening overview, `ConfirmModal` gates on donation/payment refunds & user unblocks, and `PaginationBar` pagination across admin audit tables.
- **Phases 10–13 (AI Intelligence Centre):** Upgraded `InvestigationWorkbench.tsx` and `AdminInvestigations.tsx` with module filter tabs, `<PasswordField>` on v2 login, real multipart proof PDF/image upload (`uploadCampaignDocument`), bounded LLM briefing trigger (`generateCampaignBriefing`), LangGraph step-trace pills, `RiskGauge`, and `HashChip` Sepolia verification.
- **Phase 14 (Responsive Optimization):** Added `.dash-grid-collapsed`, `.grid-span-2`, mobile scrollable `.tabs`, compact viewport spacing under `620px`/`920px`, and `@media print` receipt formatting.
