# INTERVIEW_AND_DEMO_GUIDE — Technical Demo Script, Interview Drill & Final Audit

## 1. 6-Minute Technical Demo Walkthrough (Synthetic Data Only)

Follow this exact sequence during recruiter calls or technical interviews (Handbook §11 & §14):

1. **Create Campaign & Security Hygiene (1 min):**
   - Show incomplete profile guard blocking campaign creation until verified.
   - Submit a synthetic INR campaign (status stays `"pending"` for admin approval).
2. **Private Proof Upload & OCR Findings (1 min):**
   - Upload a synthetic quotation PDF via `POST /api/v2/campaigns/{id}/documents` (`202` queued/completed).
   - Explain why files save to `PRIVATE_UPLOAD_DIR` by UUID after `%PDF-` / PNG / JPEG magic-byte checks, never inside public static folders.
   - Show OCR extraction comparing invoice INR amount vs campaign goal and handling injection text cleanly inside `<untrusted_evidence>`.
3. **INR Checkout & ML + Graph Leads (1 min):**
   - Execute a zero-money INR donation through `SandboxCheckoutModal` (`POST /api/payments/create-order` -> HMAC `verify`) and inspect PostgreSQL `SELECT ... FOR UPDATE` protection against over-funding.
   - Show `iforest-v2-inr-6f` + NetworkX `SELF_DONATION_PATTERN` (`is_calibrated=False` investigative lead only).
4. **Citation-Grounded RAG Search (1 min):**
   - Click **Index Campaign Docs** -> **Search Chunks (Offline)** in `AdminInvestigations` (`/admin/investigations`).
   - Highlight strict `campaign_id` SQL filtering, fake `cited_chunk_ids` stripping, and honest abstention on irrelevant questions.
5. **LangGraph Investigation Agent & Human-in-the-Loop (1 min):**
   - Click **Run Investigation Agent** -> point out `step_trace`, conditional branch (`missing_or_uncertain_evidence` vs `elevated_risk_signals`), and prompt-injection warnings.
   - Click **Human: Needs Info / Approve Case** (`POST /api/v2/admin/investigations/{id}/decision`) — emphasizing that AI drafts evidence while **only humans decide**.
6. **Read-Only Ethereum Sepolia Audit (1 min):**
   - Inspect **Sepolia Blockchain Receipt Verification**: explain `chain_id=11155111`, `DonationStored` decoding (`amount × 100` paise), ZERO `WALLET_PRIVATE_KEY` needed for verification, and why on-chain hashes prove **event submission immutability**, *not* off-chain bill truthfulness.

---

## 2. High-Frequency Technical Interview Q&A (CrowdShield AI Edition)

1. **Why run FastAPI (`:8000`) alongside Flask (`:5000`) instead of rewriting everything at once?**
   - *Answer:* Incremental strangler-fig migration kept existing login/campaign/payment tests green at every checkpoint while letting new AI/ML, Pydantic v2, async upload, and `pgvector` features adopt clean `Router → Schema → Service → Repository` layering without risky big-bang rewrites.

2. **How do you prevent double-crediting or over-funding when two donors verify payments simultaneously?**
   - *Answer:* `PaymentRepository` locks both the `PaymentTransaction` and `Campaign` rows via `SELECT ... FOR UPDATE`, returns idempotent `already_verified: true` if already `paid`, converts legacy `USD` totals explicitly at `USD_TO_INR_RATE`, and caps remaining campaign goal inside the same database transaction before committing.

3. **Why shouldn't an Isolation Forest score be shown as "82% chance of fraud"?**
   - *Answer:* Tree isolation depth produces an **uncalibrated outlier rank**, not a Bayesian probability. In CrowdShield AI (`models.py` & `detector_v2.py`), every assessment stores `is_calibrated=False`, pairs ML outputs with reason codes + false-positive mitigation for normal small/late-night gifts, and routes cases for human review.

4. **How did you fix data leakage when training `iforest-v2-inr-6f`?**
   - *Answer:* `trainer.py` splits train and held-out test sets (`75% / 25%` stratified) *before* fitting `StandardScaler`, reports Precision (`0.973`), Recall (`0.9474`), F1 (`0.96`), PR-AUC (`0.9972`), and FPR (`0.0033`) on borderline synthetic cases, and drops all PII (emails, names, IPs).

5. **How does CrowdShield AI defend against prompt injection inside uploaded PDFs?**
   - *Answer:* Three layers: (1) `extractor.py` & `prompts.py` detect imperative strings (`Ignore previous instructions`) and escape `</untrusted_evidence>` delimiter tags; (2) `LLMService`, `RagService`, and `InvestigationService` preserve `contains_untrusted_directives = True` deterministically server-side regardless of what the LLM outputs; (3) neither OCR, RAG, nor LangGraph owns write access to `campaign.status` or `users`.

6. **How do you stop RAG hallucinations and cross-campaign data leaks?**
   - *Answer:* `RagRepository` enforces `WHERE DocumentChunk.campaign_id == :id` inside the SQL/`pgvector` `<=>` query itself (`only_confirmed_docs` optional), abstains without calling the LLM below `min_similarity`, and strips any `cited_chunk_ids` not present in the retrieved `allowed_ids` set (`citation_mismatch_detected = True`, `grounded = False`).

7. **What distinguishes your LangGraph workflow from an unconstrained chatbot?**
   - *Answer:* It uses `StateGraph(InvestigationState)` + `MemorySaver` (`thread_id`, `recursion_limit=12`), invokes strictly allow-listed Python tools (`ALLOWED_READONLY_TOOLS` — raising `403 tool_not_allowed` on write/SQL attempts), routes conditionally across missing proof vs. elevated risk vs. standard evidence, and always ends in `status="draft_ready", human_decision="pending"`.

8. **Why do you verify Sepolia transactions with read-only RPC calls instead of `blockchain.store_donation()`?**
   - *Answer:* Signing transactions requires `WALLET_PRIVATE_KEY` and gas fees; verifying inclusion via `eth_getTransactionReceipt` + Web3 `DonationStored().process_receipt(receipt)` requires zero private keys, catches reverted (`status=0`), pending (`TransactionNotFound`), wrong chain ID, and DB subunit (`× 100`) mismatches cleanly.

9. **What security bugs did you catch during hardening (Phase 15) and containerization (Phase 16)?**
   - *Answer:* Bounded upload reads (`file.read(MAX_UPLOAD_BYTES + 1)`) prevented unbounded RAM allocation before size rejection (`413`); middleware added `nosniff`, `DENY`, `no-referrer`, and `Cache-Control: no-store` on `/auth` & `/admin` routes; and checking `backend/app.py` caught Flask binding to `127.0.0.1` instead of `0.0.0.0` inside Docker.

10. **What happens in production if `DATABASE_URL` works but `LLM_API_KEY` and `ETHEREUM_RPC_URL` are unset?**
    - *Answer:* `/api/v2/health/ready` checks core dependencies (`database: ok`, `private_storage: ok`, `ml_detector: ok`) and returns `200 ready` while honestly reporting external integrations as `unconfigured`; LLM briefing, RAG synthesis, and Sepolia verification fail closed with clear HTTP `503` codes instead of fabricating outputs.

---

## 3. Final Acceptance Checklist (Handbook §14 Audit)

| Category | Requirement | Local Repo Status | Notes / Verification |
|---|---|---|---|
| **Product** | Roles (`Public`, `Donor`, `Owner`, `Admin`) & RBAC enforced backend + frontend | ✅ Verified | `test_security_phase15.py` (21 admin endpoints) + `requirements.test.mjs` (`AdminRoute`) |
| **Product** | End-to-end INR checkout, refunds, webhooks & legacy USD preservation | ✅ Verified | `test_api.py` + `test_payments_phase7.py` + `requirements.test.mjs` |
| **Code & DB** | Clean migration & rollback scripts + no committed `.env` or secrets | ✅ Verified | Alembic `0001` & `0002` upgrade/downgrade roundtrip tested; `.gitignore` & `.dockerignore` checked |
| **AI & ML** | PII-free features, leakage-free evaluation, uncalibrated score warnings | ✅ Verified | `test_ml_graph_phase8.py` + `AI_ML_EXPLANATION.md` |
| **Docs & RAG** | Magic-byte private storage, campaign-isolated RAG, citation check & eval | ✅ Verified | `test_documents_phase9.py`, `test_llm_phase10.py`, `test_rag_phase11.py` |
| **Agent** | Allow-listed read-only LangGraph tools, injection guard & HITL gate | ✅ Verified | `test_agent_phase12.py` |
| **Blockchain** | Read-only Sepolia `DonationStored` decoding & honest limitations | ✅ Verified | `test_blockchain_phase13.py` |
| **Quality & Ops** | Backend tests, TypeScript check, Frontend tests, Vite build, CI workflow | ✅ Verified | `unittest`, `compileall`, `tsc --noEmit`, `node --test`, `vite build`, `test_ci_ops_phase17.py` |
| **Live External** | Live Docker build/run, live Postgres+pgvector, Redis, Tesseract, Live LLM/Sepolia | ⏳ Target Infra | Verified via static/offline tests locally; ready to run once Docker Desktop / Postgres / keys are configured |
