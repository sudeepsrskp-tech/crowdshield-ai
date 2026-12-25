# CrowdFundPro — Complete Setup Guide

This guide walks through setting up and running the full-stack application locally (MySQL, Flask REST API, React + Vite frontend, ML anomaly model, and optional Ethereum Sepolia blockchain integration).

---

## 1. Prerequisites

- **Python 3.10+** (this workspace includes `backend/myenv/` using Python 3.12)
- **Node.js 18+ & npm**
- **MySQL 8.0+** running locally

---

## 2. Database Setup (MySQL)

1. Ensure your local MySQL server is running (default port `3306`).
2. Import `backend/schema.sql` to create `crowdfunding_db`, all 7 tables, and the seed admin account:

```powershell
cd backend
mysql -u root -p < schema.sql
```

Default seeded admin credentials (change after first login):
- **Email:** `admin@crowdfundpro.com`
- **Password:** `Admin@123`

---

## 3. Backend Setup (Flask API)

1. Copy `.env.example` to `.env` if you haven't already, and update `MYSQL_USER` / `MYSQL_PASSWORD` / `SECRET_KEY`:

```powershell
cd backend
Copy-Item .env.example .env
```

2. Activate the virtual environment and install dependencies (already installed in `backend/myenv/`):

```powershell
.\myenv\Scripts\Activate.ps1
pip install -r requirements.txt
```

3. (Optional) Re-train the Isolation Forest anomaly detection model (`ml_model.pkl`):

```powershell
python train_model.py
```

4. Start the Flask API server (`http://localhost:5000`):

```powershell
python app.py
```

Verify health check at `http://localhost:5000/api/health`.

---

## 4. Frontend Setup (React + Vite)

In a separate terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

For a production build:

```powershell
npm run build
```

---

## 5. Payment Gateway Setup (Local Demo Sandbox or Razorpay — INR)

The platform supports INR payments (`UPI`, `Credit / Debit Cards`, `Netbanking`, `Wallets`) with zero raw card/CVV/PIN storage:

### Option A: Zero-Money Local Demo Sandbox (Default for local dev)
Set in `backend/.env` to demo all checkout methods (`Success`, `Pending`, `Failed`, `Cancelled`, `Refunded`) locally without any external keys or real money:
```ini
PAYMENT_GATEWAY_MODE=sandbox
SANDBOX_PAYMENT_SECRET=replace-with-local-sandbox-secret
```

### Option B: Razorpay Checkout (Test Mode or Live Mode)
1. Create a Razorpay account and switch to **Test Mode** in the [Razorpay Dashboard](https://dashboard.razorpay.com).
2. Under **Account & Settings → API Keys**, click **Generate Test Key** to get your `Key ID` and `Key Secret`.
3. Update `backend/.env` (never commit `.env`):
   ```ini
   PAYMENT_GATEWAY_MODE=razorpay
   RAZORPAY_KEY_ID=rzp_test_YOUR_KEY_ID
   RAZORPAY_KEY_SECRET=YOUR_RAZORPAY_KEY_SECRET
   RAZORPAY_WEBHOOK_SECRET=YOUR_RAZORPAY_WEBHOOK_SECRET
   ```
4. Configure a webhook in Razorpay (**Account & Settings → Webhooks**) pointing to `<your-public-backend-url>/api/payments/webhook` with the same `RAZORPAY_WEBHOOK_SECRET` and enable events:
   - `payment.captured`, `payment.authorized`, `order.paid`
   - `payment.failed`
   - `refund.created`, `refund.processed`
   - `payment.dispute.created`, `payment.dispute.closed`

If `RAZORPAY_KEY_ID` or `RAZORPAY_KEY_SECRET` is missing or left as a placeholder, the checkout screen displays a clear setup notice instead of accepting unverified donations.

---

## 6. Optional: Ethereum Sepolia Blockchain Setup

The app works completely with `BLOCKCHAIN_ENABLED=False` (donations are stored in MySQL as `off-chain`). To enable live Sepolia transactions:

1. Create a free Sepolia RPC app on [Alchemy](https://alchemy.com) and copy the HTTPS URL.
2. Fund a Sepolia test wallet using a Sepolia faucet.
3. Open [Remix IDE](https://remix.ethereum.org), paste `backend/contracts/DonationStorage.sol`, compile with Solidity `^0.8.19`, and deploy to **Sepolia Testnet** using MetaMask.
4. Update `backend/.env`:
   - `BLOCKCHAIN_ENABLED=True`
   - `ETHEREUM_RPC_URL=<your Alchemy Sepolia HTTPS URL>`
   - `WALLET_PRIVATE_KEY=<your MetaMask test wallet private key>`
   - `WALLET_ADDRESS=<your MetaMask test wallet address>`
   - `CONTRACT_ADDRESS=<deployed DonationStorage address>`
5. Restart `python app.py` and check the **Admin Panel → Blockchain Panel** tab.

---

## 7. Running Automated Tests

From `backend/`:

```powershell
.\myenv\Scripts\python.exe -m unittest discover -s tests -v
```
