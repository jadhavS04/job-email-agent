# Delivery status — Job Email Agent (v2.0.0)

## What is included
- Modular FastAPI multi-user backend (`backend/config.py`, `db.py`, `security.py`, `billing.py`, `ai_router.py`, `gmail_service.py`, `main.py`)
- Modern React 18 + Vite SaaS frontend (`frontend/src/*`, built into `frontend/dist/`)
- Authentication (register, login, logout, password reset) and per-user tenant isolation
- Encrypted per-user Gmail OAuth (`gmail.send` scope), safe `test-send`, duplicate guards, and `DELIVERY_UNCERTAIN` recovery
- PDF resume upload/parsing (`pypdf`), skill-match scoring, and editable draft/job review workflow
- Centralized Gemini AI model router with token/cost tracking and monthly spend cap
- Configurable subscription tiers (`free`, `sprint`, `job_seeker`, `pro`), backend quota enforcement, Razorpay Checkout UI, signature verification, and idempotent webhooks
- Automated offline SaaS test suite (`tests/test_saas_backend.py`)

## Production infrastructure status
- Supabase PostgreSQL and private Supabase Storage adapters are included. Supabase project provisioning, secrets, data migration, backup policy and live smoke tests remain deployment tasks.
- Local SQLite/disk storage remains supported for development and rollback.

## Before public production deployment
- Configure production HTTPS domain, `SECRET_KEY`, Google OAuth verification, and Razorpay live keys + webhook URL
- Keep `DRY_RUN=true` and `AUTOPILOT_ENABLED=false` during development/testing
