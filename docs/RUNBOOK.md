# RUNBOOK — Exact Setup, Run, and Test Commands (Windows PowerShell)

All commands below were checked against this repository on **Python 3.12.1** (`backend/myenv/`) and **Node.js v24.16.0**.

## 1. Prerequisites
- MySQL running locally on port `3306` (`crowdfunding_db` schema imported from `backend/schema.sql`)
- `backend/.env` copied from `backend/.env.example` with local DB credentials and placeholder/local keys (`PAYMENT_GATEWAY_MODE=sandbox` for ₹0 local demo)
- Seeded admin account in `backend/schema.sql`: `admin@crowdfundpro.com` (change default password in production)

---

## 2. Start the Backend Server (Flask API on `:5000`)
From `backend/`:
```powershell
.\myenv\Scripts\python.exe app.py
```
Verify health check in browser or PowerShell:
```powershell
Invoke-RestMethod http://localhost:5000/api/health
```
Optional ML model retrain:
```powershell
.\myenv\Scripts\python.exe train_model.py
```

---

## 3. Start the Frontend Server (Vite React App on `:5173`)
From `frontend/`:
```powershell
npm install   # only needed once
npm run dev
```
Open: `http://localhost:5173`

Production frontend build (verified passing):
```powershell
npm run build
```

---

## 4. Baseline Automated Test Results (Verified in Phase 1)

### Backend Unit Tests (`backend/`)
```powershell
.\myenv\Scripts\python.exe -m unittest discover -s tests -v
```
- **Observed Result**: `Ran 51 tests in 5.521s — OK` (0 failures, 0 errors).
- **Important Caveat**: Tests use Flask `test_client` with `MagicMock` / patched `db.query_db`, `get_db`, `fetch_provider_payment`, and `fraud_risk.query_db`; they do **not** hit a live MySQL instance or Sepolia RPC during test execution.

### Frontend Unit Tests (`frontend/`)
```powershell
node --test tests/keystroke.test.mjs tests/login.test.mjs tests/requirements.test.mjs
```
- **Observed Result**: `tests 15, pass 15, fail 0` (uses custom Node DOM harness + esbuild transform + mocked Axios calls).

### Frontend Production Build (`frontend/`)
```powershell
npm run build
```
- **Observed Result**: `vite build` succeeded (`109 modules transformed`, output written to `frontend/dist/`).

---

## 5. Recommended Git Safety Backup Command (Run Manually Before Phase 2)
Right now `main` has uncommitted changes across 29 tracked files and 11 untracked files/directories. Before starting feature upgrades:
```powershell
git status
git add .
git commit -m "chore: baseline working crowdfunding app before CrowdShield AI upgrade"
git checkout -b feature/crowdshield-upgrade
```
*(Double check `git status` before staging to confirm `backend/.env` stays ignored by `.gitignore`.)*
