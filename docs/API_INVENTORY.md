# API_INVENTORY — Current Flask REST API

Base URL in development: `http://localhost:5000` (session cookie auth unless noted).

## 1. System Health (`backend/app.py`)
| Method | Endpoint | Auth | Purpose & Output |
|---|---|---|---|
| GET | `/api/health` | Public | Returns service status, `currency` (`INR`), `payment_currency`, `usd_to_inr_rate`, `payment_gateway` availability (no secrets), `pow_difficulty`, `ml` model status, and blockchain connectivity |

## 2. Authentication & Profile (`backend/routes/auth.py` — prefix `/api/auth`)
| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| GET | `/api/auth/config` | Public | Returns PoW difficulty, biometric thresholds, `max_failed_login_attempts` (3), `login_block_hours` (6) |
| POST | `/api/auth/register` | Public | Registers user, verifies PoW, hashes password (`scrypt`), stores Fernet-encrypted keystroke baseline (`biometric_enrolled`) |
| POST | `/api/auth/login` | Public | Verifies PoW, active block check, password hash + 3-attempt counter, keystroke check (`200` match/fallback, `202` uncertain challenge + signed `fallback_token`, `403` blocked) |
| POST | `/api/auth/logout` | Public | Clears Flask session |
| GET | `/api/auth/me` | Public | Returns current logged-in user object (`user: null` if unauthenticated) |
| PUT | `/api/auth/profile` | Login | Updates profile fields, sets `profile_complete`, records `PROFILE_UPDATED` velocity signal |
| PUT | `/api/auth/password` | Login | Verifies current password, updates password hash, refreshes or clears keystroke profile, logs `PASSWORD_UPDATED` |

## 3. Campaigns (`backend/routes/campaigns.py` — prefix `/api/campaigns`)
| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| GET | `/api/campaigns` | Public | Lists `approved` + `is_active` campaigns with `q`, `filter` (`all`/`active`/`funded`), `sort` (`newest`/`funded`/`goal`), INR conversions, paid `donation_count` |
| GET | `/api/campaigns/<id>` | Public / Owner / Admin | Returns campaign details + up to 25 paid donations; hides pending/rejected campaigns from public (`404`) |
| POST | `/api/campaigns` | Login + Complete Profile | Creates campaign (`status='pending'`, `currency='INR'`, goal `₹100`–`₹1,00,00,000`) and logs campaign velocity signal |
| PUT | `/api/campaigns/<id>` | Creator / Admin + Profile | Updates non-approved campaign and resets `status='pending'` |
| DELETE | `/api/campaigns/<id>` | Creator / Admin | Deletes campaign only when `donation_count == 0` |
| GET | `/api/campaigns/mine` | Login | Lists current user's campaigns in all statuses |

## 4. Donations & Analytics (`backend/routes/donations.py`)
| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| POST | `/api/campaigns/<id>/donate` | Login | Signature-verified completion (`400 payment_verification_required` if unverified; rejects raw card/CVV fields) |
| GET | `/api/donations/mine` | Login | Current user's donations with INR conversion, `payment_method`, `payment_status`, `reason_codes` |
| GET | `/api/stats` | Login | Donor timeline points (INR converted, excluding refunded donations) |
| GET | `/api/blockchain-status` | Public | Public blockchain connection status, network, block height, total on-chain transactions |

## 5. Payments & Webhooks (`backend/routes/payments.py` — prefix `/api/payments`)
| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| GET | `/api/payments/config` | Public | Returns gateway mode (`sandbox`/`razorpay`), `configured`, `supported_methods` (`upi`, `card`, `netbanking`, `wallet`), `key_id` (only if configured), INR metadata |
| POST | `/api/payments/create-order` | Login + Complete Profile | Validates campaign/amount/method/INR, rejects raw card fields (`400`), creates pending order in paise (`201`) or `503` if keys missing |
| POST | `/api/payments/verify` | Login | Verifies `HMAC-SHA256` signature + provider payment state (`captured`/`authorized`/`pending`/`failed`), idempotently credits donation (`201` or `200 already_verified` or `202 pending`) |
| POST | `/api/payments/sandbox/simulate` | Login (Sandbox only) | Mints server-side `sandbox` signature for `captured`/`pending` or marks `failed`; returns `403` in `razorpay` mode |
| POST | `/api/payments/cancel` | Login | Marks owner's `pending` order as `cancelled` (`409` if already paid/refunded) |
| POST | `/api/payments/failure` | Login | Marks owner's `pending` order `failed`, sanitizes reason, records `payment_failure` signal |
| GET | `/api/payments/mine` | Login | Lists user's payment attempts across all lifecycle states (`pending`, `paid`, `failed`, `cancelled`, `refunded`) |
| POST | `/api/payments/<id>/sync` | Login / Admin | Queries provider order status and settles pending orders to `paid` or `failed` |
| POST | `/api/payments/webhook` | `X-Razorpay-Signature` or `X-Payment-Signature` | Handles `payment.captured`, `payment.authorized`, `order.paid`, `payment.failed`, `refund.created`, `refund.processed`, `*.dispute.created`, `*.dispute.closed` idempotently |

## 6. Notifications (`backend/routes/notifications.py` — prefix `/api/notifications`)
| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| GET | `/api/notifications` | Login | Latest 30 notifications for current user |
| POST | `/api/notifications/<id>/read` | Login | Marks single notification read |
| POST | `/api/notifications/read-all` | Login | Marks all user's unread notifications read |

## 7. Admin (`backend/routes/admin.py` — prefix `/api/admin`)
| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| GET | `/api/admin/campaigns` | Admin | Lists campaigns (`?status=pending\|approved\|rejected`) with INR conversion |
| POST | `/api/admin/campaigns/<id>/approve` | Admin | Approves campaign and notifies creator |
| POST | `/api/admin/campaigns/<id>/reject` | Admin | Rejects campaign with optional reason and notifies creator |
| POST | `/api/admin/campaigns/<id>/toggle-active` | Admin | Flips campaign `is_active` visibility |
| GET | `/api/admin/stats` | Admin | Paid revenue/average in INR, ML status, pending campaigns, pending payments, refunds, active blocks, unread alerts, pending risk events |
| GET | `/api/admin/donations` | Admin | Lists donations (`?suspicious=true` filter) with `risk_level`, `reason_codes`, `payment_method`, `payment_status` |
| POST | `/api/admin/donations/<id>/review` | Admin | Clears false positive (`clear`/`false_positive`) or confirms suspicious (`flag`/`confirm`) |
| POST | `/api/admin/donations/<id>/refund` | Admin | Initiates gateway/legacy refund, sets `payment_status='refunded'`, deducts converted campaign balance |
| GET | `/api/admin/payments` | Admin | Lists gateway `payment_transactions` (`?status=` filter) |
| POST | `/api/admin/payments/<id>/refund` | Admin | Calls provider refund API + `process_payment_refund` + logs `ADMIN_REFUND_PROCESSED` |
| GET | `/api/admin/risk-events` | Admin | Lists fraud risk audit events (`?status=` filter) |
| POST | `/api/admin/risk-events/<id>/review` | Admin | Clears or confirms risk event and syncs linked campaign/donation flags |
| GET | `/api/admin/users` | Admin | Lists users, paid donation counts, and active block status |
| GET | `/api/admin/login-blocks` | Admin | Lists active non-expired blocks |
| POST | `/api/admin/login-blocks/<id>/unblock` | Admin | Unblocks user early, resets `failed_login_attempts=0`, notifies user |
| GET | `/api/admin/keystroke-logs` | Admin | Latest 100 aggregate keystroke + PoW attempt records (masked emails, zero raw keys) |
| POST | `/api/admin/notify/<user_id>` | Admin | Sends custom admin notification |
| GET | `/api/admin/blockchain` | Admin | Blockchain config, node stats, DB on-chain records matched with `getAllDonations()` |
