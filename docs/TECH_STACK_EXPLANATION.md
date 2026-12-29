# TECH_STACK_EXPLANATION — Why Each Tool Is Used in CrowdShield AI

A plain-English reference covering every technology in your upgrade roadmap—built for fast understanding and technical interviews.

---

## 1. Frontend Technologies

| Tool | What It Is | Why We Picked It for CrowdShield AI | Interview Takeaway |
|---|---|---|---|
| **React 18** | Component-based UI library | Already powers your app; makes reusable Cards, Modals, Dashboards, and Investigation tabs clean to compose. | Declarative UI driven by props & state; one-way data flow keeps UI predictable. |
| **TypeScript** | JavaScript with static type checking | Catches mismatched backend JSON fields (e.g., `goal_amount_inr` vs `goal_amount`, risk `enum` values) *before* users hit runtime crashes. | Prevents API contract drift between FastAPI schemas and React components. |
| **Tailwind CSS** | Utility-first CSS styling system | Speeds up responsive layouts, status badges, and investigation workbench panels cleanly without conflicting stylesheets. | Fast consistent UI iteration; preserves existing design tokens nicely. |
| **React Router + Axios** | Client routing & HTTP client | Guards protected/admin pages (`RouteGuards`) and centralizes auth headers + error interceptors. | Client routing improves UX; backend still enforces real authorization. |

---

## 2. Backend & Database Technologies

| Tool | What It Is | Why We Picked It | Interview Takeaway |
|---|---|---|---|
| **Python + FastAPI** | Modern async-ready API framework with native type hints | Replaces boilerplate request parsing with automatic validation, dependency injection (`Depends()`), and auto-generated OpenAPI (`/docs`). | Clean separation of HTTP routing from business logic; ideal for Python ML/AI ecosystems. |
| **Pydantic** | Runtime data validation library | Rejects malformed amounts, forged enum statuses, or wrong-shaped webhook payloads before touching the database. | Enforces strict input/output contracts cleanly. |
| **PostgreSQL** | Production relational database | Stronger concurrency, constraints, JSONB support, and supports **`pgvector`** natively—eliminating the need for a separate vector DB server! | ACID transactions (`FOR UPDATE`) + relational joins + vector search in one database. |
| **SQLAlchemy + Alembic** | Python ORM & versioned schema migration tool | Replaces raw string SQL (`db.py`) and runtime `ALTER TABLE` hacks with safe, repeatable, rollback-capable database migrations. | Tracks every schema evolution cleanly across dev, CI, and production. |
| **JWT + Passlib/Werkzeug** | Signed stateless auth tokens + salted password hashing | Works cleanly for decoupled SPA/mobile/API clients while keeping RBAC claims verifiable per request. | Authentication (`who`) + Authorization (`what role allowed`) enforced server-side. |
| **Redis + Celery** | In-memory broker + distributed background task queue | Offloads slow OCR, embedding generation, and agent runs so web API threads stay responsive. | Prevents HTTP request timeouts and handles retries cleanly. |

---

## 3. Machine Learning, Graph, OCR, RAG & Agents

| Tool | What It Is | Why We Picked It | Interview Takeaway |
|---|---|---|---|
| **Scikit-learn (Isolation Forest) + NumPy/Pandas** | Unsupervised anomaly detection algorithm | Already in your codebase; isolates unusual donation amounts/frequencies without needing thousands of confirmed fraud labels on day one. | Outputs uncalibrated anomaly indicators—always paired with human review & metrics (`Precision/Recall/PR-AUC`). |
| **NetworkX** | Python graph library | Models donors, accounts, and campaigns as nodes & donations as edges to spot coordinated rings without needing a separate graph database at project scale. | Connected components & bursts act as investigation leads, not proof of guilt. |
| **OCR + Structured Extraction** | Image/PDF text reader + schema mapper | Converts uploaded medical estimates/invoices into readable text & fields (`amount`, `date`, `issuer`) to compare against campaign owner claims. | Untrusted input: always record extraction confidence and never feed raw commands into prompts. |
| **pgvector + Embeddings + LLM** | Vector column extension + semantic search + language model (**RAG**) | Finds the most relevant chunks of approved campaign documents and forces answers to cite exact retrieved sources. | RAG grounds LLM answers in real stored evidence and admits when evidence is missing. |
| **LangGraph** | Stateful graph-based agent orchestrator | Unlike a freeform chatbot, LangGraph gives deterministic control over nodes, conditional routing, retry limits, and **human-in-the-loop** pauses before any admin action. | Bounded read-only tools + explicit workflow state prevent runaway or destructive AI actions. |

---

## 4. Blockchain & DevOps

| Tool | What It Is | Why We Picked It | Interview Takeaway |
|---|---|---|---|
| **Solidity + Sepolia + Web3.py** | Ethereum smart contract + testnet + Python SDK | Reuses `DonationStorage.sol` to anchor donation hashes & audit events on an immutable public testnet ledger. | Proves timestamped record existence cleanly, without mistaking on-chain inclusion for off-chain truth verification. |
| **Docker & Docker Compose** | Container packaging + local multi-service orchestrator | Runs React, FastAPI, PostgreSQL+pgvector, Redis, and Celery identically on Windows, Linux, and cloud servers. | Eliminates *"works on my machine"* environment bugs. |
| **GitHub Actions** | Automated CI/CD runner | Runs tests, linting, type checks, and Docker builds automatically on every pull request so broken code cannot merge silently. | Automated quality gate before deployment. |
