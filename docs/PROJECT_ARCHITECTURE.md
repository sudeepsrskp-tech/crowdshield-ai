# PROJECT_ARCHITECTURE — Target CrowdShield AI System Design

**Phase 2 Deliverable** | Shows how our current Flask + MySQL app evolves cleanly into **CrowdShield AI** without deleting working features prematurely.

---

## 1. Plain-English Analogy

Think of **CrowdShield AI** like an **automated airport border & bank compliance team**:
- **Frontend (React + TypeScript + Tailwind)** is the service counter where donors, creators, and admins interact.
- **FastAPI Backend** is the security desk: it checks who you are (**JWT + RBAC**), verifies forms (**Pydantic**), and enforces business rules.
- **PostgreSQL + pgvector** is the locked filing vault storing users, campaigns, INR/USD transactions, audit logs, and searchable document vectors.
- **Redis + Celery** is the back-office conveyor belt so slow jobs (reading scanned PDFs via OCR, computing embeddings, updating risk graphs) never freeze the donor's browser.
- **ML + NetworkX + LLM + RAG + LangGraph** act as the **research analysts**: they flag unusual timing/amounts, notice linked accounts, extract invoice text, look up citations, and write a structured draft briefing.
- **Human Admin** is the senior judge who reads the analysts' cited evidence and makes the final decision.
- **Ethereum Sepolia Contract** is the tamper-evident public notary receipt proving *when* a verified donation record was submitted.

---

## 2. Target Architecture Diagram

```text
+-----------------------------------------------------------------------+
|                    FRONTEND (React 18 + Vite)                         |
|   TypeScript + Tailwind CSS + Typed Service Clients (src/services/)   |
+-----------------------------------+-----------------------------------+
                                    | HTTPS JSON + Authorization: Bearer JWT
                                    v
+-----------------------------------------------------------------------+
|                 BACKEND API (Python + FastAPI)                        |
|   Routers (HTTP) -> Pydantic Schemas -> Services (Rules) -> Repos     |
+--------+--------------------------+---------------------------+-------+
         |                          |                           |
         v (Fast Sync DB ops)       v (Slow Async Jobs)         v (Chain)
+------------------+      +---------------------+     +-----------------+
|   PostgreSQL 16  |      | Redis + Celery      |     | Sepolia Service |
|  SQLAlchemy ORM  |      | - OCR + Extraction  |     | Web3.py + ABI   |
|  Alembic Migr.   |      | - Chunk + Embed     |     | Verify Receipts |
|  + pgvector ext  |      | - ML + NetworkX     |     | & Events        |
+--------+---------+      +----------+----------+     +-----------------+
         ^                           |
         |                           v
         |        +--------------------------------------+
         +--------|      AI & INVESTIGATION ENGINE       |
                  |  - Scikit-learn Isolation Forest     |
                  |  - NetworkX Account/Donation Graph   |
                  |  - RAG Retriever (pgvector + cites)  |
                  |  - LangGraph Agent (READ-ONLY tools) |
                  +------------------+-------------------+
                                     | Draft Evidence Report
                                     v
                  [ Admin Human Decision + Audit Log ]
```

---

## 3. Clean Code Layering Pattern (`Router → Schema → Service → Repository → Model`)

In the current Flask code, route handlers (`backend/routes/*.py`) parse JSON, check permissions, run SQL, and format responses all inside one function. In CrowdShield AI's upgraded FastAPI layer, every backend feature splits cleanly into 5 small, testable pieces:

1. **Model (`models/`)**: SQLAlchemy class describing a database table (`User`, `Campaign`, `Donation`, `Document`).
2. **Schema (`schemas/`)**: Pydantic class validating what enters and exits the API (`CampaignCreate`, `CampaignRead`).
3. **Repository (`repositories/`)**: Focused DB read/write functions (`get_campaign_by_id`, `create_donation`).
4. **Service (`services/`)**: Pure business rules (`verify_payment_and_credit`, `assess_risk`, `build_investigation_context`) — easy to unit-test!
5. **Router (`routers/`)**: Thin HTTP layer receiving requests, checking dependencies (`get_current_user`, `require_admin`), calling the service, and returning JSON.

---

## 4. Synchronous vs. Asynchronous Execution Strategy

| Operation | Execution Style | Why? |
|---|---|---|
| Login, JWT verify, Browse campaigns, Create payment order, Verify signature | **Synchronous HTTP** | User expects `< 300ms` immediate feedback; must finish reliably inside DB transaction |
| OCR text extraction & structured field parsing from uploaded PDF/image | **Async Queue (Redis + Celery)** | OCR takes 1–10 seconds; returning `202 Accepted` + status polling keeps UI fast |
| Document chunking + vector embeddings (`pgvector`) | **Async Queue** | External embedding call / local embedding inference shouldn't block file upload |
| NetworkX graph + Isolation Forest re-scoring | **Sync baseline + Async deep enrichment** | Fast numeric check stays instant; full graph metrics update asynchronously cleanly |
| LangGraph multi-step Investigation Agent | **Triggerable Investigation Job / Endpoint** | Runs bounded read-only tool calls cleanly and saves structured `InvestigationReport` |

---

## 5. Gradual Coexistence & Migration Rule

1. During Phases 3–7, your existing Flask (`:5000`) + MySQL (`crowdfunding_db`) application stays **100% intact and runnable**.
2. We build new React TypeScript modules and FastAPI services side-by-side cleanly, verifying parity with automated integration tests before retiring any legacy route.

---

## 6. CrowdShield AI 2.0 Frontend Design System & UI Architecture

The upgraded frontend unifies both backends under a cohesive **Dark Navy & Charcoal Fintech UI** (`#060913` / `#0D1322` canvas/surface, Electric Violet `#7C3AED` + Cyan `#06B6D4` accents, `Manrope`/`Inter`/`JetBrains Mono` fonts):
- **Design System Kit (`frontend/src/components/ui/`)**: `GlassCard`, `StatMetricCard`, `HashChip`, `RiskGauge`, `TrendChart`, `ToastProvider`, `ConfirmModal`, `Skeleton`, `PaginationBar`, and `DashboardSidebar`.
- **Role-Specific Modules**:
  - Public Discovery & INR Checkout: `Home.jsx`, `Campaigns.jsx`, `CampaignDetail.jsx`, `SandboxCheckoutModal.jsx`
  - Auth & Biometric Capture: `Login.jsx`, `Register.jsx`, `PasswordField.jsx`
  - Creator & Donor Workspace: `Dashboard.jsx`, `DonationReceiptModal.tsx`, `CreateCampaign.jsx`
  - Admin & AI Intelligence Centre: `AdminPanel.jsx`, `AdminLogsAndChainTabs.jsx`, `AdminInvestigations.tsx`, `InvestigationWorkbench.tsx`
