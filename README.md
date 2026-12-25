# CrowdFundPro — Intelligent Crowdfunding System with Anomaly Detection Using Blockchain

A full-stack rebuild of your crowdfunding project: **Flask REST API backend** +
**React frontend**, with Machine Learning fraud detection, Ethereum blockchain
donation records, keystroke biometric authentication + Proof-of-Work, campaign
approval workflow, and an admin panel — matching what your Phase 1 report
describes.

```
crowdfunding-rebuild/
├── backend/     Flask REST API (Python) — port 5000
└── frontend/    React app (Vite)        — port 5173
```

---

## 1. How the two halves are connected

This is **not** a server-rendered app like your original (`render_template`
+ Jinja HTML). It's a proper split:

- **Backend (`/backend`)** is a pure **JSON API**. Every route lives under
  `/api/...` and returns JSON — there is no HTML anywhere in it. Run it with
  `python app.py` and it listens on `http://localhost:5000`.
- **Frontend (`/frontend`)** is a **React single-page app** built with Vite.
  It runs its own dev server on `http://localhost:5173` and calls the Flask
  API over HTTP using `axios` (see `frontend/src/api.js`).

**Login/sessions:** the backend uses Flask's built-in signed-cookie session
(same mechanism as your original app — `session['user_id']`). The frontend's
axios instance is configured with `withCredentials: true`, so the browser
sends that session cookie on every request. Flask's `flask-cors` is
configured with `supports_credentials=True` and a specific allowed origin
(`FRONTEND_ORIGIN` in `.env`) so the cookie is actually allowed to travel
between `:5173` and `:5000` in development.

In plain terms: you log in through the React form → React POSTs to
`/api/auth/login` → Flask sets a session cookie → every future request from
React automatically includes that cookie → Flask's `login_required` /
`admin_required` decorators check `session['user_id']` exactly like before.

**In production**, you'd typically build the React app (`npm run build`,
producing static files in `frontend/dist`) and either serve those static
files from Flask itself, or host them separately (Vercel/Netlify/S3) and
point `VITE_API_BASE` at your deployed API URL — CORS is already set up to
support both approaches.

---

## 2. What's actually new versus your original zip

Your original code had real Flask + MySQL + Isolation Forest ML + Web3.py
blockchain logic — that's all preserved. What was **missing from your code**
(but described in your report) and has now been **actually implemented**:

| Feature | Status |
|---|---|
| Keystroke biometric authentication | ✅ New — `backend/keystroke.py` |
| SHA-256 Proof-of-Work on login/register | ✅ New — same file + `frontend/src/hooks/useKeystroke.js` |
| 6-hour auto-block on suspicious login | ✅ New — `login_blocks` table + `routes/auth.py` |
| Campaign approval workflow (pending/approved/rejected) | ✅ New — `status` column + `routes/admin.py` |
| Notifications ("Messages from Admin") | ✅ New — `notifications` table + routes |
| Auto-disable donations at goal | ✅ New — checked in `routes/donations.py` |
| `schema.sql` (was empty in your zip) | ✅ Written from scratch |
| Hardcoded wallet key / DB password in `config.py` | ✅ Fixed — moved to `.env`, gitignored |

---

## 3. Quick start

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # then edit .env with your MySQL password
mysql -u root -p < schema.sql   # creates crowdfunding_db + all tables + a seed admin

python train_model.py           # trains ml_model.pkl (already included, but re-run if you want)
python app.py                   # runs on http://localhost:5000
```

Seed admin account: `admin@crowdfundpro.com` / `Admin@123` — **change this password after first login.**

### Frontend

```bash
cd frontend
npm install
npm run dev                     # runs on http://localhost:5173
```

Open `http://localhost:5173` in your browser. That's the whole app.

### Blockchain (optional)

The app works completely fine with `BLOCKCHAIN_ENABLED=False` (the default) —
donations just won't get an on-chain transaction hash.

### Payment Gateway (Demo Sandbox or Razorpay — INR)

The checkout supports INR donations (`UPI`, `Credit / Debit Card`, `Netbanking`, `Wallets`) with **two modes** controlled via `backend/.env`:

- **Free Local Demo Sandbox (`PAYMENT_GATEWAY_MODE=sandbox` — default in local `.env`)**: Runs completely locally with **zero real money**, no external Razorpay signup, and an interactive Demo Checkout Simulator (supporting Success, Pending, Failure, Cancellation, and Admin Refunds) while keeping full server-side order creation and `HMAC-SHA256` verification.
- **Razorpay Test / Live (`PAYMENT_GATEWAY_MODE=razorpay`)**: Uses your Razorpay `Key ID` / `Key Secret` and webhook secret:

```ini
PAYMENT_GATEWAY_MODE=razorpay
RAZORPAY_KEY_ID=rzp_test_YOUR_KEY_ID
RAZORPAY_KEY_SECRET=YOUR_RAZORPAY_KEY_SECRET
RAZORPAY_WEBHOOK_SECRET=YOUR_RAZORPAY_WEBHOOK_SECRET
```

Then configure your Razorpay webhook URL (`<your-api>/api/payments/webhook`) with `RAZORPAY_WEBHOOK_SECRET` for `payment.captured`, `order.paid`, `payment.failed`, `refund.created`, `refund.processed`, and dispute events. See `SETUP_GUIDE.md` for full details.

To turn blockchain on:

1. Get a free Sepolia RPC URL from [Alchemy](https://alchemy.com).
2. Get Sepolia testnet ETH from a faucet (e.g. `sepoliafaucet.com`) into a
   MetaMask wallet.
3. Deploy `backend/contracts/DonationStorage.sol` via [Remix IDE](https://remix.ethereum.org)
   to Sepolia, using your wallet.
4. In `backend/.env`, set `BLOCKCHAIN_ENABLED=True` and fill in
   `ETHEREUM_RPC_URL`, `WALLET_PRIVATE_KEY`, `WALLET_ADDRESS`, `CONTRACT_ADDRESS`.
5. Restart the backend.

See `SETUP_GUIDE.md` for more detail.

---

## 4. Project structure

```
backend/
  app.py                 Flask app factory, registers all route blueprints
  config.py               All settings, loaded from .env (no hardcoded secrets)
  db.py                    Tiny MySQL query helper
  keystroke.py             Biometric feature extraction + PoW verification  ← NEW
  ml_model.py               Isolation Forest anomaly detector
  blockchain.py             Web3.py wrapper around the smart contract
  contracts/DonationStorage.sol
  schema.sql                 Full DB schema + seed admin           ← was empty before
  train_model.py
  routes/
    auth.py                    register / login / logout / profile / password  ← keystroke+PoW+block logic lives here
    campaigns.py                 browse / create / detail / "my campaigns"
    donations.py                   donate (ML + blockchain) / donation history
    admin.py                        approve/reject campaigns, users, blocks, keystroke logs, blockchain panel  ← NEW workflow
    notifications.py                  "Messages from Admin" feed

frontend/
  src/
    api.js                    axios instance (withCredentials: true)
    hooks/useKeystroke.js       keydown/keyup capture + client-side PoW solver  ← NEW
    context/AuthContext.jsx       current user, session-aware
    components/                     Navbar, Footer, CampaignCard, RouteGuards, Alert
    pages/
      Home, Login, Register, Campaigns, CampaignDetail,
      CreateCampaign, Dashboard, AdminPanel
    styles/index.css               full custom design system (no Tailwind/Bootstrap)
```

---

## 5. API reference (all under `http://localhost:5000`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/auth/register` | — | Create account + save keystroke baseline |
| POST | `/api/auth/login` | — | Login with keystroke check + PoW |
| POST | `/api/auth/logout` | session | Clear session |
| GET | `/api/auth/me` | — | Current user (or `null`) |
| PUT | `/api/auth/profile` | login | Update profile fields |
| PUT | `/api/auth/password` | login | Change password |
| GET | `/api/campaigns` | — | Public approved+active campaigns |
| GET | `/api/campaigns/:id` | — | Campaign detail + donations |
| POST | `/api/campaigns` | login | Submit campaign (status=pending) |
| GET | `/api/campaigns/mine` | login | Your campaigns, any status |
| GET | `/api/payments/config` | — | Payment gateway status, currency (`INR`), supported methods |
| POST | `/api/payments/create-order` | login | Create pending INR Razorpay order server-side |
| POST | `/api/payments/verify` | login | Verify Razorpay HMAC signature + payment before crediting donation |
| POST | `/api/payments/cancel` | login | Cancel pending checkout without charging |
| POST | `/api/payments/failure` | login | Record checkout failure safely |
| GET | `/api/payments/mine` | login | Your gateway payment history & statuses |
| POST | `/api/payments/webhook` | HMAC sig | Verified Razorpay & custom payment webhooks |
| POST | `/api/campaigns/:id/donate` | login | Signature-verified donation completion (requires Razorpay signature) |
| GET | `/api/donations/mine` | login | Your completed/refunded donation history |
| GET | `/api/admin/payments` | admin | All payment orders & statuses |
| POST | `/api/admin/payments/:id/refund` | admin | Trigger & record verified refund |
| GET | `/api/notifications` | login | Your notifications |
| POST | `/api/notifications/:id/read` | login | Mark read |
| GET | `/api/admin/stats` | admin | Dashboard numbers |
| GET | `/api/admin/campaigns?status=` | admin | Filter by pending/approved/rejected |
| POST | `/api/admin/campaigns/:id/approve` | admin | Approve + notify creator |
| POST | `/api/admin/campaigns/:id/reject` | admin | Reject + notify creator |
| POST | `/api/admin/campaigns/:id/toggle-active` | admin | Show/hide |
| GET | `/api/admin/donations?suspicious=true` | admin | Fraud monitoring |
| GET | `/api/admin/users` | admin | All users + block status |
| GET | `/api/admin/login-blocks` | admin | Active 6-hour blocks |
| POST | `/api/admin/login-blocks/:id/unblock` | admin | Manual unblock |
| GET | `/api/admin/keystroke-logs` | admin | PoW / keystroke audit log |
| POST | `/api/admin/notify/:user_id` | admin | Send a message to a user |
| GET | `/api/admin/blockchain` | admin | Chain stats + on-chain donations |
| GET | `/api/blockchain-status` | — | Public chain health check |

---

## 6. Honest notes / known limitations

- **Keystroke biometrics** here is a genuine implementation (dwell/flight
  timing, rolling-average baseline, distance threshold), but it is a
  simplified statistical model appropriate for a student project — not a
  production-grade biometric system. It will occasionally false-flag if you
  type very differently than usual (fast vs. slow, phone vs. keyboard).
- **Proof-of-Work** here is a genuine SHA-256 puzzle solved client-side, but
  its purpose is educational/anti-automation, not cryptographic security —
  same spirit as your report describes.
- **Blockchain** donor address is always the zero address (same limitation
  your original had) since there's no MetaMask wallet-connect flow — the
  backend signs transactions with its own configured wallet key, not the
  donor's.
