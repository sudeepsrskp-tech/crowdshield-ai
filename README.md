# CrowdShield AI — Intelligent Crowdfunding Trust & Fraud-Intelligence Platform

**CrowdShield AI** is an incremental full-stack upgrade of **CrowdFundPro** combining transparent Indian Rupee (`INR`) crowdfunding, keystroke behavioral biometrics + Proof-of-Work authentication, server-side HMAC payment verification, Isolation Forest ML + NetworkX graph risk analysis, private document upload + async OCR, citation-grounded pgvector RAG, a read-only LangGraph investigation agent with mandatory human review, and Ethereum Sepolia testnet transaction recording + read-only receipt verification.

> **Core Responsibility Principle:** AI, ML, Graph, RAG, and Blockchain signals are **investigative aids only** — uncalibrated scores never auto-ban users, approve/reject campaigns, or move funds. Final decisions always belong to human administrators with immutable audit logs.

---

## 1. System Architecture

```text
                React 18 + TypeScript + Vite UI (:5173)
                  │                              │
     Flask Session API (:5000)          FastAPI v2 API (:8000, Bearer JWT)
     [api.js / Legacy Core]             [v2Api.ts / CrowdShield AI Modules]
                  │                              │
                  ▼                              ├─► PostgreSQL 16 + pgvector (17 ORM models, Alembic)
            MySQL 8.0                            ├─► Redis + Celery Worker (Async OCR + private_uploads)
         (Legacy v1 DB)                          ├─► ML v2 (Isolation Forest) + NetworkX Donor Graph
                                                 ├─► Bounded LLM Client + Citation-Verified RAG
                                                 ├─► Read-Only LangGraph StateGraph Agent (HITL Gate)
                                                 └─► Ethereum Sepolia Testnet Recording & Receipt Verifier
```

Deep dives:
- [PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md)
- [FILE_STRUCTURE_GUIDE.md](docs/FILE_STRUCTURE_GUIDE.md)
- [PRD.md](docs/PRD.md)

---

## 2. Technology Stack & Engineering Rationale

| Layer | Technologies Used | Why Selected |
|---|---|---|
| **Frontend** | React 18, TypeScript (`strict`), Vite, Tailwind CSS, Axios | Incremental TS adoption keeps legacy JSX working while typing v2 investigation contracts & UI states (`LoadingState`, `ErrorState`, `EmptyState`). |
| **Backend v2 (Parallel)** | FastAPI, Pydantic v2, SQLAlchemy 2.1, Alembic, PyJWT (`HS256`) | Clean `Router → Schema → Service → Repository` separation, OpenAPI `/docs`, live RBAC + `token_version` revocation, and versioned SQL migrations. |
| **Backend v1 (Preserved)** | Flask 3, PyMySQL, Werkzeug (`scrypt`) | Preserves the original working application untouched during incremental migration. |
| **Databases** | PostgreSQL 16 (`pgvector` `VECTOR(384)` + `JSONB`), MySQL 8 | Strict ACID transactions (`SELECT ... FOR UPDATE`), hybrid pgvector cosine search, and clean relational foreign-key auditability. |
| **Async Workers & OCR** | Redis 7, Celery 5, `pypdf`, Pillow, `pytesseract` | Keeps HTTP fast while extracting text from validated PDFs/images stored privately outside web directories. |
| **ML & Graph** | Scikit-learn (`IsolationForest`), NumPy, Pandas, NetworkX | Leakage-free 6-feature INR anomaly pipeline (`iforest-v2-inr-6f`) + bipartite donor-campaign coordination signals without PII bias. |
| **GenAI, RAG & Agent** | Bounded `httpx` client (OpenAI/Gemini/Ollama), custom chunker/`local-hash-384`, `langgraph` (`StateGraph`, `MemorySaver`) | Token clamping, `<untrusted_evidence>` injection defense, strict citation verification, read-only tools, and mandatory admin sign-off. |
| **Blockchain** | Solidity (`DonationStorage.sol`), `web3` 8.0 (`eth-account`) | Records `storeDonation` on Sepolia (`chain_id=11155111`) when enabled, plus read-only receipt & `DonationStored` ABI event verification without exposing private keys. |
| **DevOps & CI** | Docker, multi-stage Nginx SPA, Docker Compose, GitHub Actions | Reproducible builds, non-root backend user, gated CI checks, deep readiness (`/api/v2/health/ready`), and documented rollback procedures. |

---

## 3. Quick Start (Local Development — Windows / macOS / Linux)

### A. Environment Setup (Placeholders Only — Never Commit `.env`)
1. Backend local config: copy `backend/.env.example` to `backend/.env` and set your secrets and `PAYMENT_GATEWAY_MODE=sandbox` for zero-money INR testing.
2. Seed Flask admin user *(in `backend/schema.sql` — change default credentials outside local dev)*.

### B. Run All 3 Servers Locally
```powershell
# Terminal 1 — Legacy Flask API (:5000)
backend\myenv\Scripts\python.exe backend\app.py

# Terminal 2 — CrowdShield AI FastAPI v2 + Swagger /docs (:8000)
backend\myenv\Scripts\uvicorn.exe fastapi_app.main:app --app-dir backend --reload --port 8000

# Terminal 3 — React + Vite UI (:5173)
npm --prefix frontend run dev
```

Open `http://localhost:5173` (UI), click **🛡 AI Workspace** (`/admin/investigations`) when signed in as admin, or browse `http://localhost:8000/docs` for interactive FastAPI v2 OpenAPI endpoints.

### C. Containerized Stack (`Docker Compose`)
*(Requires Docker Desktop / Docker Engine installed on your host)*
```bash
cp .env.docker.example .env.docker   # replace all CHANGE_ME secrets
docker compose --env-file .env.docker up --build
```
Services orchestrated in [docker-compose.yml](docker-compose.yml): `postgres` (`pgvector/pgvector:pg16`), `redis`, `migrate` (`alembic upgrade head`), `fastapi` (`:8000`), `celery_worker`, `mysql` (`:3306`), `flask` (`:5000`), and `frontend` (`:5173`).

---

## 4. Database, Migrations & Synthetic ML Evaluation

- **Migrations:** [DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) covers all 17 PostgreSQL tables (`0001_initial_crowdshield` through `0004_add_campaign_archive_metadata` and `bd8efde6e6b0`). Run cleanly with `alembic -c backend/alembic.ini upgrade head`.
- **ML Methodology ([AI_ML_EXPLANATION.md](docs/AI_ML_EXPLANATION.md)):**
  - `iforest-v2-inr-6f` trains on `75%` split *before* fitting `StandardScaler` to prevent leakage, excluding all PII.
  - Measured synthetic held-out evaluation (`backend/fastapi_app/ml/artifacts/ml_model_v2.joblib`): **Precision `0.973`**, **Recall `0.9474`**, **F1 `0.96`**, **PR-AUC `0.9972`**, **FPR `0.0033`** (always surfaced alongside `is_calibrated=False`).
- **RAG Retrieval Evaluation ([RAG_EXPLANATION.md](docs/RAG_EXPLANATION.md)):**
  - `GET /api/v2/admin/rag/eval` measures **Hit@K** and **MRR** over a synthetic campaign evidence corpus, enforcing `campaign_id` isolation, irrelevant-query abstention, and server-side fake citation rejection.

---

## 5. Automated Verification & Honest Environment Caveats

Latest verified local test commands from repository root:
```powershell
backend\myenv\Scripts\python.exe -m compileall -q backend\fastapi_app backend\routes backend\tests
backend\myenv\Scripts\python.exe -m unittest discover -s backend\tests -v
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
```

- **Backend tests:** `unittest` covers Flask v1 core, Keystroke/PoW biometrics, INR currency conversions, Razorpay/Sandbox webhooks, FastAPI/SQLAlchemy/Alembic schemas, JWT/RBAC, ML v2 + NetworkX, Document Upload + OCR, Bounded LLM + injection escaping, RAG citations/eval, LangGraph workflows, Web3 ABI verification, HTTP security headers + abuse matrix, Docker Compose config validation, and Readiness/CI workflows.
- **Frontend checks:** Strict TypeScript compilation (`tsc --noEmit`), Vite production build (`npm run build`), and Node DOM harness tests (`npm test`).
- **Honest Limitations:**
  - Unit/integration backend tests run against temporary Alembic-migrated SQLite files (`PostgreSQL` `pgvector` `<=>` SQL is verified by SQLAlchemy Postgres dialect compilation), mocked MySQL connections for legacy Flask routes, and mocked HTTP/Web3 transports when `LLM_API_KEY`, live Razorpay keys, and `ETHEREUM_RPC_URL` are unset.
  - Frontend tests mock Axios (`api`/`v2Api`) in Node's DOM harness rather than requiring live backend ports.
  - On Windows hosts without `tesseract.exe`, `redis-server`, or Docker Desktop installed, image OCR degrades safely to `uncertain`, Redis queues mark `queued_retry`, and Dockerfiles are validated via `PyYAML` static checks until executed in Docker Desktop or Linux GitHub Actions CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

---

## 6. Documentation & Learning Guides

- **Architecture & Requirements:** [PRD.md](docs/PRD.md) | [PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md) | [TECH_STACK_EXPLANATION.md](docs/TECH_STACK_EXPLANATION.md) | [API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md)
- **AI / ML / Blockchain Deep Dives:** [AI_ML_EXPLANATION.md](docs/AI_ML_EXPLANATION.md) | [RAG_EXPLANATION.md](docs/RAG_EXPLANATION.md) | [LANGGRAPH_AGENT_GUIDE.md](docs/LANGGRAPH_AGENT_GUIDE.md) | [BLOCKCHAIN_GUIDE.md](docs/BLOCKCHAIN_GUIDE.md)
- **Operations & Portfolio Mastery:** [RUNBOOK.md](docs/RUNBOOK.md) | [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) | [INTERVIEW_AND_DEMO_GUIDE.md](docs/INTERVIEW_AND_DEMO_GUIDE.md) | [LEARNING_ROADMAP.md](docs/LEARNING_ROADMAP.md) | [DAILY_PROGRESS.md](docs/DAILY_PROGRESS.md)
