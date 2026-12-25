# DATABASE_NOTES — Current MySQL Schema (`crowdfunding_db`)

Defined in `backend/schema.sql` using MySQL `InnoDB` (`utf8mb4_unicode_ci`). All queries currently run via raw parameterized SQL in `backend/db.py` (no SQLAlchemy ORM or Alembic migrations yet).

## 1. Current Tables (10 Total)

| Table | Primary Key | Key Columns | Foreign Keys | Notes |
|---|---|---|---|---|
| `users` | `id` | `username` (UQ), `email` (UQ), `password_hash`, `is_admin`, `full_name`..`bio`, `profile_complete`, `failed_login_attempts` | — | Seed admin inserted (`admin123`) |
| `keystroke_profiles` | `id` | `user_id` (UQ), `protected_profile`, `sample_count`, legacy avg fields (`0`) | `user_id → users.id` (`CASCADE`) | Stores encrypted JSON typing baseline (no raw keys) |
| `keystroke_logs` | `id` | `email_attempt` (masked), `event_type`, aggregate counts (`pause_count`, `backspace_count`, `long_press_count`), `distance_score`, `match_status`, `is_suspicious`, `pow_hash`, `pow_nonce` | `user_id → users.id` (`SET NULL`) | Audit log for Admin Keystroke/PoW tab |
| `login_blocks` | `id` | `user_id`, `reason`, `blocked_until`, `unblocked_early` | `user_id → users.id` (`CASCADE`) | Stores 6-hour suspicious/password lockouts |
| `campaigns` | `id` | `title`, `description`, `goal_amount`, `current_amount`, `currency` (default `'INR'`), `status` (`ENUM`), `is_active`, `risk_flagged`, `risk_reasons`, `updated_at`, `reviewed_at` | `creator_id → users.id` (`CASCADE`) | Existing legacy campaign rows preserved as `'USD'` before `'INR'` default was set |
| `donations` | `id` | `amount`, `currency` (default `'INR'`), `payment_method`, `payment_status`, `provider_order_id`, `provider_payment_id`, `is_suspicious`, `anomaly_score`, `risk_level`, `risk_reasons`, `review_status`, `tx_hash`, `donated_at` | `campaign_id → campaigns.id`, `donor_id → users.id` (`CASCADE`) | `payment_status` distinguishes `'paid'` vs `'refunded'` |
| `notifications` | `id` | `user_id`, `title`, `message`, `type`, `is_read` | `user_id → users.id` (`CASCADE`) | User/Admin alert inbox |
| `fraud_risk_events` | `id` | `entity_type`, `entity_id`, `user_id`, `event_type`, `risk_score`, `risk_level`, `reason_codes`, `review_status`, `provider_event_id` (UQ) | `user_id → users.id` (`SET NULL`) | Reason codes & idempotent webhook event log; no card/PII data |
| `payment_transactions` | `id` | `provider`, `payment_method`, `amount`, `amount_paise`, `currency`, `receipt` (UQ), `provider_order_id` (UQ), `provider_payment_id` (UQ), `provider_refund_id`, `status` (`ENUM`), `failure_reason`, `verified_at` | `user_id → users.id`, `campaign_id → campaigns.id`, `donation_id → donations.id` | Tracks `pending`, `paid`, `failed`, `cancelled`, `refunded` |
| `sandbox_payments` | `id` | `provider_order_id` (UQ), `provider_payment_id` (UQ), `provider_refund_id`, `payment_method`, `amount_paise`, `currency`, `status` (`ENUM`), `failure_reason` | — | Local zero-money gateway simulator state |

---

## 2. Currency Semantics (Critical Rule to Preserve in Migration)
- Each campaign and donation carries its own explicit `currency` (`'INR'` or historical `'USD'`).
- Cross-currency arithmetic (e.g., an INR donation to a legacy `'USD'` campaign, refund deduction, or Admin revenue aggregation) converts explicitly via `Config.USD_TO_INR_RATE` (`85.0`) without mutating historical stored amounts.

---

## 3. PostgreSQL + pgvector Additions Needed in Phase 5+
When migrating to PostgreSQL (`Phase 5` onward), we will map these tables cleanly and add CrowdShield AI tables:
- `documents` & `document_findings` (private uploaded evidence metadata, OCR text, extracted fields, confidence, review status)
- `document_chunks` (`vector` column via `pgvector` for RAG retrieval)
- `risk_assessments` (explicit calibrated/uncalibrated score, model version, graph/ML features)
- `investigations` (LangGraph workflow state, draft report, human reviewer decision)
- `audit_logs` & `blockchain_records` (normalized append-only audit trail + Sepolia event verification records)
