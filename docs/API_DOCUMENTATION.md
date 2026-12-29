# API_DOCUMENTATION — CrowdShield AI FastAPI v2 Reference

**Phase 7 Deliverable** | OpenAPI interactive docs: `http://127.0.0.1:8000/docs`  
All v2 endpoints sit under `/api/v2` and coexist safely alongside Flask v1 (`http://localhost:5000/api/*`).

---

## 1. Authentication & Security Conventions
- **JWT Bearer Header**: Send `Authorization: Bearer <access_token>` from `POST /api/v2/auth/login`.
- **Token Revocation**: Changing a password (`PUT /api/v2/auth/password`) or receiving a lockout increments `users.token_version`, invalidating prior JWTs immediately (`401`).
- **Forbidden Payment Fields**: Sending `card_number`, `pan`, `cvv`, `cvc`, `expiry`, `upi_pin`, `mpin`, `otp`, or `bank_account` to any endpoint returns `400` (`code: "sensitive_payment_data_rejected"`).
- **Safe Error Envelope**: Every domain/validation/system error returns JSON `{ "error": "...", "code": "...", "request_id": "..." }` without stack traces or internal SQL.

---

## 2. System Health (`/api/v2`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/api/v2/health` | Public | Returns service name, version, `default_currency` (`INR`), `payment_currency` (`INR`), `usd_to_inr_rate`, and `/docs` path without secrets |

---

## 3. Authentication & RBAC (`/api/v2/auth`)

| Method | Path | Auth | Request / Response Summary |
|---|---|---|---|
| `GET` | `/api/v2/auth/config` | Public | PoW difficulty, biometric distance thresholds, max attempts (`3`), lockout hours (`6`), JWT expiration |
| `POST` | `/api/v2/auth/register` | Public | Hashes password (`scrypt`), verifies PoW, stores encrypted keystroke baseline cleanly -> `201` + `UserPublic` |
| `POST` | `/api/v2/auth/login` | Public | Verifies PoW, active 6h lockout, password countdown (`3 -> 2 -> 1 -> 403`), keystroke check -> `200` JWT, `202` uncertain fallback, or `403` blocked |
| `GET` | `/api/v2/auth/me` | JWT | Returns `UserPublic` verified against live `token_version` & active lockouts |
| `PUT` | `/api/v2/auth/profile` | JWT | Updates profile details, sets `profile_complete`, logs `AuditLog` |
| `PUT` | `/api/v2/auth/password` | JWT | Verifies current password, updates hash, rotates `token_version`, returns fresh JWT |
| `POST` | `/api/v2/auth/admin/users/{user_id}/unblock` | Admin JWT | Clears active `LoginBlock`s, resets failure counter, logs audit trail & notifies user |

---

## 4. Campaigns (`/api/v2/campaigns` & `/api/v2/admin/campaigns`)

| Method | Path | Auth | Purpose & Guardrails |
|---|---|---|---|
| `GET` | `/api/v2/campaigns` | Public | Lists `approved` + active campaigns with `?q=`, `?filter=all\|active\|funded`, `?sort=newest\|funded\|goal`, INR conversion & progress `%` |
| `GET` | `/api/v2/campaigns/mine` | JWT | Lists caller's campaigns across all statuses (`pending`, `approved`, `rejected`) |
| `GET` | `/api/v2/campaigns/{campaign_id}` | Public / Owner / Admin | Returns approved campaign publicly or non-approved item to owner/admin (`404` otherwise) |
| `POST` | `/api/v2/campaigns` | JWT + Complete Profile | Creates campaign (`goal_amount` `₹100`–`₹1,00,00,000`, `currency='INR'`, `status='pending'`) -> `201` |
| `PUT` | `/api/v2/campaigns/{campaign_id}` | Owner / Admin + Profile | Updates non-approved campaign, resets `status='pending'`, records edit velocity signal |
| `DELETE` | `/api/v2/campaigns/{campaign_id}` | Owner / Admin | Deletes campaign only when `donation_count == 0` (`400` if funded) |
| `POST` | `/api/v2/admin/campaigns/{campaign_id}/approve` | Admin JWT | Approves campaign, sets `reviewed_at`, notifies creator, logs `AuditLog` |
| `POST` | `/api/v2/admin/campaigns/{campaign_id}/reject` | Admin JWT | Rejects campaign with optional `reason`, notifies creator, logs `AuditLog` |

---

## 5. INR Payments, Webhooks & Donations (`/api/v2/payments` & `/api/v2/donations`)

| Method | Path | Auth | Purpose & Concurrency Rules |
|---|---|---|---|
| `GET` | `/api/v2/payments/config` | Public | Active gateway mode (`sandbox`/`razorpay`), INR metadata (`₹`, `en-IN`), supported methods (`upi`, `card`, `netbanking`, `wallet`), missing env var list (never secrets) |
| `POST` | `/api/v2/payments/create-order` | JWT + Complete Profile | Validates approved/unfunded campaign, `INR`, `₹1`–`₹1,00,00,000`, creates server order in paise -> `201` or `503` if keys missing |
| `POST` | `/api/v2/payments/sandbox/simulate` | JWT (Sandbox only) | Mints server HMAC checkout signature for `captured`/`pending` or marks `failed` (`403` in `razorpay` mode) |
| `POST` | `/api/v2/payments/verify` | Owner JWT | Verifies `HMAC-SHA256` signature + provider state -> locks campaign/order (`FOR UPDATE`), checks goal limit, scores ML/risk, credits atomically (`201` or `200 already_verified` or `202 pending` or `402 failed`) |
| `POST` | `/api/v2/payments/cancel` | Owner JWT | Cancels pending order cleanly without altering balances (`409` if already paid/refunded) |
| `POST` | `/api/v2/payments/failure` | Owner JWT | Marks pending order failed, redacts card-like digit sequences, tracks repeat failures |
| `GET` | `/api/v2/payments/mine` | JWT | Lists caller's payment lifecycle attempts (`pending`, `paid`, `failed`, `cancelled`, `refunded`) |
| `POST` | `/api/v2/payments/{payment_id}/sync` | Owner / Admin JWT | Reconciles pending bank/UPI payment against provider order payments API |
| `POST` | `/api/v2/payments/webhook` | `X-Razorpay-Signature` / `X-Payment-Signature` | Raw-body HMAC verified + `provider_event_id` deduplicated handler for captures, failures, refunds & disputes |
| `POST` | `/api/v2/admin/payments/{payment_id}/refund` | Admin JWT | Calls provider refund API + idempotently deducts converted credit from `campaigns.current_amount` |
| `POST` | `/api/v2/campaigns/{campaign_id}/donate` | JWT | Requires server order + provider signature (`400 payment_verification_required` otherwise) |
| `GET` | `/api/v2/donations/mine` | JWT | Donor ledger with converted INR amounts, `payment_method`, `payment_status`, and `reason_codes` |
| `GET` | `/api/v2/donations/stats` | JWT | Donor paid INR timeline excluding refunded donations |
