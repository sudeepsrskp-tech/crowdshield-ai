# CURRENT_ARCHITECTURE — How CrowdFundPro Works Today

## 1. High-Level Request Flow

```text
  [ React 18 SPA (:5173) ]
        │  HTTP + JSON + Session Cookie (withCredentials: true)
        ▼
  [ Flask REST API (:5000) ]  ──(routes/ + decorators.py)──▶  [ Service / Domain Modules ]
                                                                ├─ keystroke.py (biometrics + PoW)
                                                                ├─ payment_gateway.py (sandbox/Razorpay)
                                                                ├─ currency.py (INR + legacy USD)
                                                                ├─ fraud_risk.py (reason codes + webhook HMAC)
                                                                ├─ ml_model.py (IsolationForest .pkl)
                                                                └─ blockchain.py (Web3 -> Sepolia)
                                                                        │
                                                                        ▼
                                                              [ MySQL (db.py raw SQL) ]
```

---

## 2. Four Core Journeys Explained Simply

### A. User Authentication (Login with Keystroke Shield + Lockout)
1. In `Login.jsx`, while typing the password, `useKeystroke.js` records hold duration (`dwell`), gap between keys (`flight`), pauses (`>= 500ms`), long holds (`>= 450ms`), and backspaces inside browser memory—never storing password characters.
2. When the user clicks **Sign In**, `solvePow()` finds a `pow_nonce` whose SHA-256 hash starts with `Config.POW_DIFFICULTY` (`4`) leading zeros.
3. React posts `{ email, password, keystroke: { features }, pow_nonce }` to `POST /api/auth/login`.
4. `routes/auth.py` checks:
   - Valid Proof-of-Work nonce
   - Any active 6-hour `login_blocks` row (auto-expiring stale blocks)
   - Password hash (`werkzeug.security.check_password_hash`); increments `failed_login_attempts` and locks for 6 hours on attempt 3
   - Compares keystroke features against decrypted `Fernet` baseline (`keystroke_profiles.protected_profile`)
   - Normal match/fallback → sets Flask signed cookie (`session["user_id"]`); Uncertain → returns HTTP `202` with signed fallback token for retry/fallback; Suspicious → inserts 6-hour block + danger notification.

### B. Campaign Creation & Approval
1. Logged-in user checks `user.profile_complete` (`ProfileTab` in `Dashboard.jsx`).
2. User submits `CreateCampaign.jsx` → `POST /api/campaigns` checks `_require_complete_profile()`, validates title/description/INR goal (`₹100` to `₹1,00,00,000`), inserts with `status='pending'` and `currency='INR'`.
3. `fr.record_campaign_change_signal()` tracks rapid edits (`>= 3` in 1 hour flags campaign for review without rejecting submission).
4. Admin opens `AdminPanel.jsx` (`Pending Campaigns`) and calls `/api/admin/campaigns/<id>/approve` or `/reject`, notifying the creator.

### C. Payment Checkout, Verification, ML Screening & Blockchain Storage
1. Donor on `CampaignDetail.jsx` fetches `GET /api/payments/config` (learns whether `sandbox` or `razorpay` mode is active and loads supported INR methods: `upi`, `card`, `netbanking`, `wallet`).
2. Donor submits amount + method → `POST /api/payments/create-order` validates campaign active/unfunded & profile complete, creates a server-side order in INR paise, and inserts `payment_transactions(status='pending')`. Campaign `current_amount` is **not** changed yet.
3. In `sandbox` mode, `SandboxCheckoutModal.jsx` calls `POST /api/payments/sandbox/simulate` to mint an `HMAC-SHA256` signature on the server (`status`: `captured`, `pending`, or `failed`). In `razorpay` mode, `openRazorpayCheckout()` opens Razorpay Checkout (`checkout.js`).
4. Browser calls `POST /api/payments/verify` with `{ razorpay_order_id, razorpay_payment_id, razorpay_signature }` (ignoring browser status claims).
5. `routes/payments.py` → `verify_and_finalize_order()` checks HMAC signature + provider record status (`captured`), then inside a MySQL row lock (`FOR UPDATE`) in `finalize_verified_payment()`:
   - Converts `INR` amount to `USD` (`cur_helper.to_usd()`) so `detector.predict()` evaluates against the USD-trained `ml_model.pkl`
   - Calls `fr.assess_donation_risk()` (rules + ML corroboration + mitigated late-hour false positives)
   - Inserts into `donations` (`payment_status='paid'`), updates `payment_transactions` (`status='paid'`), credits `campaigns.current_amount` (converting INR→USD if campaign is legacy USD), and writes notifications
6. Outside the DB lock, `blockchain.store_donation()` calls `DonationStorage.storeDonation(...)` on Sepolia if `BLOCKCHAIN_ENABLED=True` and updates `donations.tx_hash`.

### D. Missing Target Modules (Planned for CrowdShield AI)
- FastAPI + Pydantic + SQLAlchemy ORM + PostgreSQL + Alembic + JWT auth
- Redis + Celery background workers
- TypeScript + Tailwind frontend refactor
- Document Upload + OCR + Claim-vs-Evidence checks
- Graph relationship analysis (`NetworkX`)
- LLM + `pgvector` RAG + LangGraph read-only Investigation Agent
- Docker + GitHub Actions CI/CD
