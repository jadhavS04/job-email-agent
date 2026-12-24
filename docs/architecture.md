# Architecture — Multi-User Job Email Agent

## Backend Modules (`backend/`)

- `config.py`: Loads `.env` from project root, defines configurable `PLANS`, model tier IDs, upload limits, and fail-closed `is_dry_run()` / `is_autopilot_enabled()`.
- `db.py`: SQLite development persistence or PostgreSQL via psycopg 3 for Supabase, with parameterized SQL and schema upgrades (`users`, `sessions`, `password_resets`, `user_gmail_connections`, `oauth_states`, `resumes`, `jobs`, `applications`, `email_deliveries`, `subscriptions`, `payments`, `webhook_events`, `usage_records`).
- `security.py`: PBKDF2-HMAC-SHA256 password hashing, hashed session tokens (Bearer + HttpOnly cookie), Fernet encryption for Gmail OAuth tokens, PIL magic-byte image validation, `pypdf` PDF validation & text extraction, and sliding-window rate limiting.
- `ai_router.py`: Centralized Gemini model routing (`free` vs `paid`), structured JSON extraction, multi-field `extract_recruiter_email`, `get_eligibility_warning`, deterministic + AI skill-match scoring, tone-aware drafting, and token/cost logging with monthly spend cap enforcement.
- `gmail_service.py`: Per-user PKCE Gmail OAuth (`gmail.send` scope), encrypted credential storage/refresh, `test_send_job`, and explicit-approval `send_approved_job` with 30-day duplicate guard, atomic `SENDING` lock, and `DELIVERY_UNCERTAIN` recovery.
- `billing.py`: Plan resolution with automatic Sprint/monthly expiry, backend daily/period/resume quota enforcement, Razorpay order creation, HMAC signature verification, idempotent webhook handling (`order.paid`, `payment.captured`, `payment.failed`), and cancellation.
- `storage.py`: Local development storage or private Supabase Storage; authenticated routes stream files after tenant checks.
- `main.py`: FastAPI REST API + SPA static serving from `frontend/dist`.

## Frontend (`frontend/`)

- React 18 + Vite SPA (`frontend/src/App.jsx`, `api.js`, `styles.css`) built into `frontend/dist/` and served directly by FastAPI, with Vite dev-server proxy support on port `5173`.

Production: Supabase PostgreSQL + private Supabase Storage. See [Supabase deployment](supabase-production.md).
