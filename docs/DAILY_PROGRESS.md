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
