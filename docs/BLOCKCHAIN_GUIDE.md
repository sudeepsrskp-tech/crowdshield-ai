# BLOCKCHAIN_GUIDE — Ethereum Sepolia Verification in CrowdShield AI

## 1. Core Blockchain Concepts Explained Simply

| Term | Plain English Meaning | Where It Lives in CrowdShield AI |
|---|---|---|
| **Smart Contract** | Small immutable program deployed on Ethereum (`DonationStorage.sol`) that stores donation receipts and emits events. | [DonationStorage.sol](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/contracts/DonationStorage.sol) |
| **Contract ABI** | JSON menu describing every function (`storeDonation`, `getTotalDonations`) and event (`DonationStored`) so Python/Web3 knows how to encode/decode binary bytes. | [config.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/config.py#L92-L163) |
| **Chain ID (`11155111`)** | Numeric network ID distinguishing **Sepolia Testnet** (`11155111`) from Ethereum Mainnet (`1`) so testnet receipts cannot impersonate mainnet or vice versa. | [verifier.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/blockchain/verifier.py#L17) |
| **RPC Node (`ETHEREUM_RPC_URL`)** | HTTPS endpoint (e.g. Alchemy) letting backend code query Ethereum blocks, receipts, and contract views without running a full node. | [blockchain.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/blockchain.py) |
| **Gas Fees & Private Key** | Writing transactions (`storeDonation`) spends Sepolia ETH gas signed with `WALLET_PRIVATE_KEY`; **verifying** receipts uses **read-only RPC calls and NEVER touches private keys**. | [verifier.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/blockchain/verifier.py) |
| **Transaction Hash (`tx_hash`)** | Unique `0x` + 64-hex receipt ID linking a verified INR payment row to an immutable Sepolia block log. | `blockchain_records` table ([models.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/fastapi_app/db/models.py#L448-L470)) |

---

## 2. End-to-End Lifecycle (Submission -> Verification)

```text
[1. Donation Verified (INR HMAC)] ──► Optional write via `blockchain.store_donation()`
                                       (stores Donation in DonationStorage.sol; subunits = amount × 100)
                                               │
                                               ▼
[2. Database Audit Row Created]    ──► `blockchain_records` row (`verification_status = "pending"`)
                                               │
                                               ▼ Admin clicks Verify (Read-Only RPC — ZERO Private Key Needed)
[3. POST /api/v2/admin/blockchain/verify]
   ├── Unconfigured RPC URL  ──► 503 blockchain_rpc_not_configured
   ├── TransactionNotFound   ──► stays `pending` (not mined yet)
   ├── receipt.status == 0   ──► `failed` (transaction reverted)
   ├── Wrong chain_id / contract / missing log / amount mismatch ──► `mismatch`
   └── status == 1 + matching contract + matching DonationStored args ──► `verified` + `block_number` + `AuditLog`
```

---

## 3. Contract Inspection Finding (`DonationStorage.sol` vs `Config.CONTRACT_ABI`)
Inspecting [DonationStorage.sol](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/contracts/DonationStorage.sol) alongside [config.py](file:///c:/Users/sudee/Desktop/crowdfunding-rebuild/backend/config.py#L92-L163) shows:
- Amounts on-chain are stored as `uint256 amount` in **subunits (`amount × 100`, paise for INR)** while `fraudScore` is scaled by `× 10000`.
- `DonationStorage.sol` also defines `getDonationById(uint256)` and emits `SuspiciousDonationAlert`, whereas `Config.CONTRACT_ABI` currently exposes `DonationStored`, `storeDonation`, `getAllDonations`, `getTotalDonations`, and `getSuspiciousCount`. Our `SepoliaVerifier` decodes `DonationStored` cleanly with `errors=DISCARD` so extra logs never break parsing.

---

## 4. Responsible Interpretation (Non-Negotiable)
> **What Blockchain Proves vs. What It Does Not Prove:**
> - **Proves:** Timestamped inclusion of `DonationStored` event parameters (`transactionId`, `amount × 100`, `campaign`, `isSuspicious`) on Sepolia from submission time onward, plus consistency against CrowdShield AI's PostgreSQL ledger.
> - **Does NOT Prove:** Real-world authenticity of uploaded hospital bills, contractor quotes, or honesty of a campaign creator—those still require Phase 8 ML/Graph, Phase 9–11 Document/RAG checks, and human admin review.
