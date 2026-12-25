# PROJECT_MAP — CrowdFundPro (Phase 1 Audit Baseline)

> Audited without modifying application source code. Every path below was directly verified in the repository.

## 1. Repository Root

| Path | Role |
|---|---|
| `README.md` | Existing setup overview, project layout, and API reference table |
| `SETUP_GUIDE.md` | Windows setup instructions (MySQL, Flask, Vite, Sandbox/Razorpay, Sepolia, tests) |
| `PYTHON_INTERVIEW_PREPARATION.md` | Existing Python interview preparation notes |
| `.gitignore` | Excludes `backend/.env`, `backend/venv/`, `__pycache__/`, `*.pyc`, `frontend/node_modules/`, `frontend/dist/` |
| `docs/` | CrowdShield AI Phase 1 audit documents, learning roadmap, and daily progress log |

---

## 2. Backend (`backend/`) — Flask + MySQL + ML + Payments + Blockchain

| Path | Responsibility |
|---|---|
| `backend/app.py` | Flask application factory (`create_app()`), CORS setup, registers 6 blueprints, serves `GET /api/health` |
| `backend/config.py` | Loads environment variables from `backend/.env` (`dotenv`); holds DB, keystroke, currency, fraud, Razorpay/sandbox, and Sepolia contract ABI settings |
| `backend/db.py` | Raw PyMySQL connection helper (`get_db`, `query_db`) returning dictionaries |
| `backend/schema.sql` | Full MySQL DDL (10 tables + seed admin account) |
| `backend/requirements.txt` | Pinned Python dependencies (Flask 3.0.3, PyMySQL 1.1.0, scikit-learn 1.4.2, web3 6.20.1, etc.) |
| `backend/myenv/` | Local Python 3.12.1 virtual environment |
| `backend/keystroke.py` | Keystroke timing feature extractor, Fernet encryption, SHA-256 Proof-of-Work verification, fallback tokens |
| `backend/ml_model.py` | `AnomalyDetector` class (`IsolationForest` + `StandardScaler` + rule-based fallback) |
| `backend/train_model.py` | Generates 1,000 synthetic USD-scaled samples and trains `backend/ml_model.pkl` |
| `backend/ml_model.pkl` | Serialized `IsolationForest` + `StandardScaler` Joblib artifact |
| `backend/fraud_risk.py` | Multi-signal non-PII donation risk scoring, rapid account/campaign change tracking, custom webhook HMAC checks |
| `backend/currency.py` | INR (`en-IN`) formatting, explicit `USD <-> INR` conversions (`USD_TO_INR_RATE=85.0`), legacy USD preservation migration |
| `backend/payment_gateway.py` | Gateway abstraction supporting zero-money local `sandbox` mode and `razorpay` REST/HMAC verification + raw-card rejection |
| `backend/blockchain.py` | `BlockchainManager` wrapper around Sepolia RPC + `DonationStorage.sol` via `web3` |
| `backend/contracts/DonationStorage.sol` | Solidity smart contract storing `Donation` records and emitting `DonationStored` / `SuspiciousDonationAlert` |
| `backend/utils/decorators.py` | Session cookie guards: `login_required`, `admin_required` |
| `backend/routes/auth.py` | Register, keystroke/PoW login, 3-attempt/6h block enforcement, logout, profile update, password change |
| `backend/routes/campaigns.py` | Browse approved campaigns, campaign detail, create/edit/delete campaign, user's own campaigns |
| `backend/routes/donations.py` | Signature-gated `/donate`, donor donation history, donor chart stats, public `/api/blockchain-status` |
| `backend/routes/payments.py` | Gateway config, server-side INR order creation, HMAC verification, sandbox simulator, cancel/failure/sync, webhooks, refunds |
| `backend/routes/admin.py` | Campaign approve/reject/toggle, admin stats, donation review/refund, payment monitoring, risk queue, login unblock, keystroke logs, blockchain panel |
| `backend/routes/notifications.py` | Notification feed, mark one/all as read |
| `backend/tests/test_api.py` | 51 unit tests (Flask `test_client` with mocked DB cursors & gateway transport) |

---

## 3. Frontend (`frontend/`) — React 18 + Vite + Plain CSS

| Path | Responsibility |
|---|---|
| `frontend/package.json` | React 18.3.1, react-dom 18.3.1, react-router-dom 6.24.0, axios 1.7.2, Vite 5.3.1 |
| `frontend/vite.config.js` | Vite dev server config (`port: 5173`) |
| `frontend/index.html` | Root HTML shell loading `/src/main.jsx` |
| `frontend/src/main.jsx` | Mounts React app inside `BrowserRouter` and `AuthProvider` |
| `frontend/src/App.jsx` | Top-level routes (`/`, `/login`, `/register`, `/campaigns`, `/campaigns/:id`, `/create-campaign`, `/dashboard`, `/admin`) |
| `frontend/src/api.js` | Shared Axios client (`baseURL: http://localhost:5000`, `withCredentials: true`) |
| `frontend/src/context/AuthContext.jsx` | Session user context (`GET /api/auth/me`, `logout`, `refreshUser`) |
| `frontend/src/hooks/useKeystroke.js` | Browser key timing capture (`keydown`/`keyup`), aggregate feature builder, SHA-256 PoW solver |
| `frontend/src/utils/currency.js` | `en-IN` INR formatting (`₹`) and explicit legacy `USD` display helpers |
| `frontend/src/utils/razorpay.js` | Razorpay Checkout SDK loader (`checkout.js`) and checkout options wrapper |
| `frontend/src/components/Navbar.jsx` | Desktop/mobile nav bar with role-aware links |
| `frontend/src/components/Footer.jsx` | Page footer |
| `frontend/src/components/Alert.jsx` | Reusable success/warning/danger/info alert box |
| `frontend/src/components/CampaignCard.jsx` | Campaign summary card with progress bar and INR/legacy USD display |
| `frontend/src/components/PasswordField.jsx` | Password input with accessible Show/Hide eye toggle |
| `frontend/src/components/RouteGuards.jsx` | `ProtectedRoute` and `AdminRoute` React Router guards |
| `frontend/src/components/SandboxCheckoutModal.jsx` | Interactive ₹0-real-money demo payment modal (Success / Pending / Failure / Cancel) |
| `frontend/src/pages/Home.jsx` | Hero, security showcase, featured campaigns |
| `frontend/src/pages/Login.jsx` | Keystroke+PoW login, 6-hour block countdown banner, uncertain-match retry/fallback challenge |
| `frontend/src/pages/Register.jsx` | Registration with baseline keystroke enrollment + PoW |
| `frontend/src/pages/Campaigns.jsx` | Campaign search, Active/Funded filter, sorting |
| `frontend/src/pages/CampaignDetail.jsx` | Campaign description, INR donation presets, payment method selector, checkout flow, recent donations ledger |
| `frontend/src/pages/CreateCampaign.jsx` | Profile-gated campaign submission form |
| `frontend/src/pages/Dashboard.jsx` | Donor/creator tabs: Overview, My Campaigns, My Donations (+ Gateway History), Notifications, Profile, Password |
| `frontend/src/pages/AdminPanel.jsx` | Admin tabs: Overview, Pending/All Campaigns, Donations, Payments, Risk Queue, Alerts, Users & Blocks, Keystroke/PoW Logs, Blockchain Panel |
| `frontend/src/styles/index.css` | Custom CSS variables and layout styles |
| `frontend/tests/*.test.mjs` | 15 Node ES-module tests covering keystroke features, Login UI, CampaignCard, CreateCampaign, CampaignDetail, Sandbox modal, and AdminPanel |
