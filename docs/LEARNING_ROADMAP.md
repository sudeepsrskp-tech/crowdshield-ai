# LEARNING_ROADMAP — Upgrading CrowdFundPro into CrowdShield AI

**Learner**: Sudeep  
**Rule**: Learn → Plan → Approve → Build one bounded feature → Explain line-by-line → Test → Hands-on practice → Commit.  
Never delete the working Flask + React + MySQL app while building the CrowdShield AI upgrade; migrate and prove each piece incrementally.

| Phase | Title | Handbook Link | Core Technologies Learned | Key Deliverable | Status |
|---|---|---|---|---|---|
| **Phase 1** | Existing Project Audit & Git Protection | Handbook §6 | Repo structure, architecture tracing, Git backup | `PROJECT_MAP.md`, `CURRENT_ARCHITECTURE.md`, `API_INVENTORY.md`, `DATABASE_NOTES.md`, `RUNBOOK.md`, `RISK_REGISTER.md`, baseline tests | **Completed (Awaiting Git Commit + Phase 2 Go-Ahead)** |
| **Phase 2** | System Architecture & Product Requirements | Handbook §7 Ph.2 | Roles, RBAC boundaries, user stories, acceptance criteria | Product Requirements Doc (Donor, Creator, Admin), `PROJECT_ARCHITECTURE.md`, edge cases | Pending |
| **Phase 3** | Frontend Foundation & TypeScript/Tailwind | Handbook §7 Ph.3 | TypeScript types, Tailwind CSS, API service boundary, UI states | `src/services/` API layer, TS configs, loading/empty/error patterns | Pending |
| **Phase 4** | Backend Architecture & FastAPI Fundamentals | Handbook §7 Ph.4 | FastAPI, Pydantic schemas, dependency injection, OpenAPI `/docs` | Running FastAPI app (`/health`), service/repo pattern, `TECH_STACK_EXPLANATION.md` | Pending |
| **Phase 5** | Database Design & PostgreSQL Migration | Handbook §7 Ph.5 | PostgreSQL, SQLAlchemy ORM, keys/indexes, Alembic migrations | PostgreSQL schema, `DATABASE_DESIGN.md`, MySQL→Postgres mapping + rollback plan | Pending |
| **Phase 6** | Authentication & Authorization | Handbook §4, §8B | JWT tokens, password hashing, RBAC guards, keystroke integration | FastAPI `/auth` endpoints, protected dependency guards, abuse tests | Pending |
| **Phase 7** | Campaign, Donation & INR Payment APIs | Handbook §9 | Validation, DB transactions (`FOR UPDATE`), idempotency, webhooks | FastAPI campaign & INR checkout APIs + `API_DOCUMENTATION.md` | Pending |
| **Phase 8** | ML Anomaly Detection v2 & NetworkX Graph | Handbook §7 Ph.6 | Feature engineering, Isolation Forest, NetworkX, Precision/Recall/PR-AUC | Measured holdout baseline, model versioning, `AI_ML_EXPLANATION.md` | Pending |
| **Phase 9** | Document Upload, Private Storage & Async OCR | Handbook §7 Ph.7 | File validation, Redis + Celery background jobs, OCR extraction | Private uploads, async OCR worker, `document_findings` + review UI | Pending |
| **Phase 10** | LLM Integration | Prompt §4E | Tokens, prompts, temperature, structured outputs, injection safety | Bounded LLM service wrapper with schemas & failure handling | Pending |
| **Phase 11** | RAG Pipeline with pgvector | Handbook §7 Ph.8 | Chunking, embeddings, pgvector similarity, source citations | Grounded Q&A over synthetic evidence, retrieval eval set, `RAG_EXPLANATION.md` | Pending |
| **Phase 12** | LangGraph Investigation Agent | Handbook §7 Ph.9 | State, nodes, edges, conditional routing, read-only tools, human-in-the-loop | Investigation agent producing draft reports (`investigations`), `LANGGRAPH_AGENT_GUIDE.md` | Pending |
| **Phase 13** | Blockchain Verification Upgrade | Handbook §7 Ph.10 | Solidity ABI, RPC lookup, events verification, Sepolia audit trail | `blockchain_records`, verified tx lookup tests, `BLOCKCHAIN_GUIDE.md` | Pending |
| **Phase 14** | Admin Investigation UI & Dashboards | Prompt §7 Ph.14 | React + TS workbench connecting ML, OCR, RAG, Agent & Blockchain | Admin Investigation Workspace keeping human decisions final | Pending |
| **Phase 15** | Testing & Security Hardening | Handbook §10 | Unit, integration, RBAC abuse, upload & prompt-injection tests | Full cross-stack verification suite | Pending |
| **Phase 16** | Docker & Docker Compose | Handbook §7 Ph.11 | Dockerfiles, multi-container networking, volumes, env placeholders | Containerized stack (Frontend, FastAPI, Postgres/pgvector, Redis, Celery) | Pending |
| **Phase 17** | CI/CD, Logging & Production Improvements | Handbook §11 | GitHub Actions, structured logs, health checks, cloud deployment | CI workflow, `DEPLOYMENT_GUIDE.md`, rollback runbook | Pending |
| **Phase 18** | Portfolio Documentation & Interview Prep | Handbook §11, §14 | Architecture storytelling, synthetic demo, Q&A drills | Final README, `FILE_STRUCTURE_GUIDE.md`, mock technical interview | Pending |
