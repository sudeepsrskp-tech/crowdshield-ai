# DEPLOYMENT_GUIDE — Production Deployment, CI/CD, Monitoring & Rollback Runbook

## 1. Pre-Deployment Checklist (Never Skip)
1. **Secrets in Secret Manager / Env Only:** Generate strong random values (`>= 32` chars) for `SECRET_KEY`, `JWT_SECRET_KEY`, `KEYSTROKE_ENCRYPTION_KEY`, `SANDBOX_PAYMENT_SECRET`, `PAYMENT_WEBHOOK_SECRET`, PostgreSQL password, and MySQL password. Never commit `.env` or `.env.docker`.
2. **Database Extensions & TLS:** Ensure managed PostgreSQL 16+ has `pgvector` enabled (`CREATE EXTENSION IF NOT EXISTS vector;` runs inside migration `0001`), and pass `?sslmode=require` on managed Postgres URLs.
3. **Payment Gateway Safety:** Set `PAYMENT_GATEWAY_MODE=razorpay` and `ALLOW_SANDBOX_IN_PRODUCTION=False` for real payments (or keep `sandbox` strictly on non-production demos).
4. **HTTPS & Origin Lock:** Serve frontend and APIs behind TLS/HTTPS reverse proxy (`FRONTEND_ORIGIN=https://your-domain.com`), set Flask `SESSION_COOKIE_SECURE=True`, and run multiple Uvicorn/Gunicorn workers behind TLS termination.
5. **Private Storage Permissions:** Mount `PRIVATE_UPLOAD_DIR` (`/var/lib/crowdshield/private_uploads`) on persistent block/object storage **outside** Nginx/public static folders.

---

## 2. Automated CI Pipeline (`.github/workflows/ci.yml`)
Every pull request to `main` and push to `main` / `feature/crowdshield-upgrade` executes 3 gated jobs:
1. **`backend-ci`**: Installs locked `backend/requirements.txt`, compiles Python syntax (`compileall`), runs the full `unittest` suite, and verifies PostgreSQL Alembic offline SQL generation (`alembic upgrade head --sql`).
2. **`frontend-ci`**: Installs locked npm dependencies (`npm ci`), runs strict TypeScript (`tsc --noEmit`), runs Node component/UI tests (`npm test`), and builds the Vite bundle (`npm run build`).
3. **`docker-build-smoke`** (runs *only after* both test jobs pass): Validates `docker-compose.yml` against `.env.docker.example` and verifies clean `backend/Dockerfile` + `frontend/Dockerfile` builds.

---

## 3. Deployment & Database Migration Sequence

### A. First-Time or Version Upgrade Deployment
```bash
# 1. Back up database BEFORE applying schema changes
pg_dump "$DATABASE_URL" > backup_before_deploy.sql

# 2. Validate compose file & pull/build containers
cp .env.docker.example .env.docker   # edit with real production secrets
docker compose --env-file .env.docker build

# 3. Run database migrations explicitly
docker compose --env-file .env.docker run --rm migrate

# 4. Start core stack cleanly
docker compose --env-file .env.docker up -d postgres redis fastapi celery_worker mysql flask frontend
```

### B. Smoke Tests After Deployment
```bash
# Liveness (fast check)
curl -f http://localhost:8000/api/v2/health

# Deep readiness (DB connectivity + ML artifact + storage + integration statuses)
curl -f http://localhost:8000/api/v2/health/ready

# Legacy Flask health
curl -f http://localhost:5000/api/health
```

---

## 4. Monitoring & Structured Logging
- Set `LOG_FORMAT=json` in production so `crowdshield.fastapi` emits single-line JSON events (`timestamp`, `level`, `logger`, `message`) compatible with Render/Railway/CloudWatch/ELK.
- Monitor `X-Request-ID` across API responses and logs without logging passwords, Bearer JWTs, card numbers, or wallet private keys.

---

## 5. Rollback Runbook (If a Release Fails)
1. **Stop traffic to bad app version** or redeploy previous tagged Git/Docker image.
2. **Revert the latest database migration only if needed** (every Phase 5–6 migration implements `downgrade()` cleanly):
   ```bash
   alembic -c backend/alembic.ini downgrade -1
   ```
3. If data corruption occurred, restore from `backup_before_deploy.sql` and verify `/api/v2/health/ready` returns `200 ready`.

---

## 6. Quick Production Troubleshooting
| Symptom | Root Cause | Fix |
|---|---|---|
| Browser blocks `/api/v2/*` with CORS error | `FRONTEND_ORIGIN` mismatches live HTTPS domain | Set exact origin (`https://app.example.com`) in env and restart FastAPI/Flask |
| `/api/v2/health/ready` returns `503` | Missing/unreachable `DATABASE_URL` or pgvector missing | Verify `DATABASE_URL` credentials, Postgres network, and `pgvector` package |
| OCR stays in `queued_retry` | Redis down or `celery_worker` not running | Start `redis` + `celery_worker` sharing `private_uploads_data` volume |
| `/admin/llm/briefing` or `/rag/query` returns `503` | `LLM_API_KEY` not set (fail-closed by design) | Configure `LLM_PROVIDER` & `LLM_API_KEY` in production secret env |
| Blockchain `/verify` returns `503` | `ETHEREUM_RPC_URL` unset or placeholder | Configure Sepolia HTTPS RPC URL in secret env |
